
const Web3 = require("web3");
const fs = require("fs");
const solc = require("solc");

async function main() {
    const web3 = new Web3("http://127.0.0.1:7545");

    // Address of the already deployed contract.
    const deployment = JSON.parse(
        fs.readFileSync("deployment_test.json", "utf8")
    );

    const address = deployment.contractAddress;

    // Compile the contract to retrieve its ABI.
    const source = fs.readFileSync("ProcessLog.sol", "utf8");
    const compiled = solc.compile(source, 1);
    const artifact = compiled.contracts[":ProcessLog"];

    if (!artifact) {
        throw new Error("Failed to compile ProcessLog.sol.");
    }

    const abi = JSON.parse(artifact.interface);
    const contract = new web3.eth.Contract(abi, address);
    const accounts = await web3.eth.getAccounts();

    // Run the accepted scenario, which emits events.
    const receipt = await contract.methods
        .runAcceptedScenario()
        .send({
            from: accounts[0],
            gas: 3000000
        });

    console.log("Transaction succeeded:", receipt.transactionHash);
    console.log("Block:", receipt.blockNumber);
    console.log("Emitted events:", Object.keys(receipt.events || {}));
}

main().catch(error => {
    console.error("Error:", error.message);
});
