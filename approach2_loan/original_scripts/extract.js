
const Web3 = require("web3");
const solc = require("solc");
const fs = require("fs");

const N = parseInt(process.argv[2] || "100", 10);
const RPC_URL = "http://127.0.0.1:7545";
const SOURCE_FILE = "Oracle_Wrapper.sol";
const OUTPUT_FILE = "event_log.csv";


const web3 = new Web3(RPC_URL);

const rnd = (a, b) =>
  a + Math.floor(Math.random() * (b - a + 1));

const NAMES = {
  1: "Enter Loan Application",
  2: "Assess Loan Risk",
  4: "Appraise Property",
  8: "Confirm Acceptance",
  16: "Assess Elegibility",
  64: "Loan app accepted",
  128: "Loan app rejected",
  2048: "Confirmation request sent"
  
};

function oracleSrc(name, params) {
  return `
pragma solidity ^0.4.24;

contract ${name} {
    struct Req {
        function (uint, uint) external returns (bool) cb;
    }

    Req[] reqs;

    function query_service(
        ${params}
        function (uint, uint) external returns (bool) cb
    ) external returns (uint) {
        reqs.push(Req(cb));
        return reqs.length - 1;
    }

    function respond(uint reqId, uint result) public {
        require(reqId < reqs.length);
        reqs[reqId].cb(reqId, result);
    }
}`;
}

function compile(sources) {
  const output = solc.compile({ sources }, 1);
  const errors = (output.errors || []).filter(
    e => e.indexOf(": Error:") !== -1
  );

  if (errors.length) {
    throw new Error(errors.join("\n"));
  }

  return output.contracts;
}

async function deploy(contractData, from) {
  const contract = new web3.eth.Contract(
    JSON.parse(contractData.interface)
  );

  return contract.deploy({
    data: "0x" + contractData.bytecode
  }).send({
    from,
    gas: 6000000
  });
}

function escapeCsv(value) {
  return `"${String(value ?? "").replace(/"/g, '""')}"`;
}

async function main() {
  console.log("Ganache connection:", RPC_URL);
  console.log("Requested instances:", N);

  if (!fs.existsSync(SOURCE_FILE)) {
    throw new Error(`File not found: ${SOURCE_FILE}`);
  }

  const accounts = await web3.eth.getAccounts();

  if (accounts.length < 4) {
    throw new Error(
      "Ganache must provide at least four accounts."
    );
  }

  const [admin, customer, acc1, acc2] = accounts;

  // 1. Compile and deploy both oracles.
  console.log("\n[1/4] Compiling and deploying the oracles");

  const c1 = compile({
    "o1.sol": oracleSrc(
      "Assess_Loan_Risk_Oracle",
      "uint a, uint b,"
    )
  });

  const c2 = compile({
    "o2.sol": oracleSrc(
      "Appraise_Property_Oracle",
      "uint c,"
    )
  });

  const o1 = await deploy(
    c1["o1.sol:Assess_Loan_Risk_Oracle"],
    admin
  );

  console.log("Oracle 1:", o1.options.address);

  const o2 = await deploy(
    c2["o2.sol:Appraise_Property_Oracle"],
    admin
  );

  console.log("Oracle 2:", o2.options.address);

  // 2. Compile and deploy the main contract.
  console.log("\n[2/4] Compiling the main contract");

 let src = fs.readFileSync(SOURCE_FILE, "utf8");

src = src
  .replace(/\bre\s*\r?\n\s*turns\b/g, "returns")
  .replace(/Assess_\s*\r?\n\s*Loan_Risk_callbak/g, "Assess_Loan_Risk_callbak")
  .replace(
    /0xd57c5778845f96d0f57d3ef42ef3792e3b53c621/gi,
    o1.options.address
  )
  .replace(
    /0xa7a83af9401a95915d4dd63b28f4966502495767/gi,
    o2.options.address
  );
  const compiled = compile({ "main.sol": src });

  const mainC =
    compiled["main.sol:BPM17_Running_Example_Contract"];

  const wlC =
    compiled["main.sol:BPM17_Running_Example_WorkList"];

  if (!mainC || !wlC) {
    throw new Error(
      "Expected contracts not found in compilation. Check the Solidity contract names."
    );
  }

  // Store the addresses of the deployed main contracts.
  const cases = [];

  console.log("\n[3/4] Deploying and running instances");

  for (let i = 0; i < N; i++) {
    console.log(`\nInstance ${i + 1}/${N}: deployment`);

    try {
      const inst = await deploy(mainC, admin);
      const mainAddress = inst.options.address;

      console.log("Main contract:", mainAddress);

      const wlAddr = await inst.methods
        .getWorkListAddress()
        .call();

      console.log("WorkList:", wlAddr);

      const wl = new web3.eth.Contract(
        JSON.parse(wlC.interface),
        wlAddr
      );

      const opt = { gas: 3000000 };

      console.log("Calling Enter_Loan_Application_callback");

    const args = [
  0,
  rnd(1000, 9000),
  rnd(50000, 300000),
  rnd(50000, 300000)
];

console.log("Arguments sent:", args);
console.log("WorkList address:", wlAddr);
console.log("Caller account:", customer);

try {
  await wl.methods
    .Enter_Loan_Application_callback(...args)
    .send({ from: customer, gas: 3000000 });

  console.log("Transaction succeeded");
} catch (error) {
  console.error("Callback failed:", error.message);
  throw error;
}
      console.log("Entry callback completed");

      const risk = rnd(50, 100);
      const prop = rnd(10, risk);

      // IMPORTANT: Oracle request IDs are not necessarily equal to
      // the instance number. This version preserves the original
      // script's logic.
      const steps = [
        async () => {
          console.log("Oracle risk response");
          await o1.methods
            .respond(i, risk)
            .send({ from: acc1, ...opt });
        },
        async () => {
          console.log("Oracle property response");
          await o2.methods
            .respond(i, prop)
            .send({ from: acc2, ...opt });
        }
      ];

      if (Math.random() < 0.5) steps.reverse();

      for (const step of steps) {
        await step();
      }

      console.log("Calling Confirm_Acceptance_callback");

      await wl.methods
        .Confirm_Acceptance_callback(0, true)
        .send({ from: customer, ...opt });

      cases.push({
        id: mainAddress,
        address: mainAddress
      });

      console.log(`Instance ${i + 1} completed`);
    } catch (error) {
      console.error(
        `FAILED at instance ${i + 1}/${N}:`,
        error.message || error
      );

      // Stop immediately; do not produce a log presented as complete
      // if execution failed.
      throw error;
    }
  }

  // 4. Extract events from the deployed contracts.
  console.log("\n[4/4] Extracting events from Ganache");

  const rows = [[
    "Case ID",
    "Event ID",
    "Activity",
    "Timestamp",
    "Resource",
    "Cost"
  ]];

  let eventId = 1;

  for (const item of cases) {
    const events = await web3.eth.getPastLogs({
      fromBlock: 0,
      toBlock: "latest",
      address: item.address,
      topics: [
        web3.utils.sha3(
          "Element_Execution_Completed(uint256)"
        )
      ]
    });

    events.sort(
      (a, b) =>
        Number(a.blockNumber) - Number(b.blockNumber) ||
        Number(a.logIndex) - Number(b.logIndex)
    );

    for (const event of events) {
      const block = await web3.eth.getBlock(event.blockNumber);
      const tx = await web3.eth.getTransaction(
        event.transactionHash
      );
      const receipt = await web3.eth.getTransactionReceipt(
        event.transactionHash
      );

      const elementId = Number(
        web3.utils.hexToNumber(event.data)
      );

      rows.push([
        item.id,
        eventId++,
        NAMES[elementId] || `Element ${elementId}`,
        new Date(
          Number(block.timestamp) * 1000
        ).toISOString(),
        tx ? tx.from : "",
        receipt ? receipt.gasUsed : ""
      ]);
    }
  }

  const csv = rows
    .map(row => row.map(escapeCsv).join(","))
    .join("\n");

  fs.writeFileSync(OUTPUT_FILE, csv, "utf8");

  console.log("\nExtraction complete.");
  console.log("Contracts analyzed:", cases.length);
  console.log("Events extracted:", rows.length - 1);
  console.log("File created:", OUTPUT_FILE);
}

main().catch(error => {
  console.error("\nERROR:", error.message || error);
  process.exit(1);
});
