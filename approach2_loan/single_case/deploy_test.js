
const Web3 = require("web3");
const solc = require("solc");
const fs = require("fs");

async function main() {
    const web3 = new Web3("http://127.0.0.1:7545");
    const accounts = await web3.eth.getAccounts();
    const source = fs.readFileSync("ProcessLog.sol", "utf8");

    const compiled = solc.compile(source, 1);
    const artifact = compiled.contracts[":ProcessLog"];

    const contract = new web3.eth.Contract(
        JSON.parse(artifact.interface)
    );

    const instance = await contract.deploy({
        data: "0x" + artifact.bytecode
    }).send({
        from: accounts[0],
        gas: 3000000
    });

    fs.writeFileSync("deployment_test.json", JSON.stringify({
        rpcUrl: "http://127.0.0.1:7545",
        contractAddress: instance.options.address,
        deployer: accounts[0]
    }, null, 2));

    console.log("Contract deployed:", instance.options.address);
}

main().catch(console.error);
