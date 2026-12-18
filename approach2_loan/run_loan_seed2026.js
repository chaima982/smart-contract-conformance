// Approach 2: run the Caterpillar loan process on an in-process Ganache with a fixed seed,
// cover the accept and both reject paths, and record the marking (storage slot 0 = tokens) after each transaction.
const path = require("path");
// node_modules (web3 1.10.4, solc 0.4.26) of the Caterpillar project: set LOAN_NODE_MODULES_DIR or keep ../../approche2
const A2 = process.env.LOAN_NODE_MODULES_DIR || path.join(__dirname, "..", "..", "approche2");
const Web3 = require(path.join(A2, "node_modules", "web3"));
const solc = require(path.join(A2, "node_modules", "solc"));
const ganache = require(path.join(process.env.HOME, "gw", "node_modules", "ganache"));
const fs = require("fs");

const SEED = 2026, N = parseInt(process.argv[2] || "100", 10);
function mulberry32(a){return function(){a|=0;a=a+0x6D2B79F5|0;let t=Math.imul(a^a>>>15,1|a);t=t+Math.imul(t^t>>>7,61|t)^t;return((t^t>>>14)>>>0)/4294967296;}}
const rand = mulberry32(SEED); const rnd = (a,b)=>a+Math.floor(rand()*(b-a+1));
const NAMES = {1:"Enter Loan Application",2:"Assess Loan Risk",4:"Appraise Property",8:"Confirm Acceptance",16:"Assess Elegibility",64:"Loan app accepted",128:"Loan app rejected",2048:"Confirmation request sent"};
const provider = ganache.provider({wallet:{deterministic:true,totalAccounts:6}, chain:{hardfork:"petersburg"}, miner:{instamine:"strict"}, logging:{quiet:true}});
const web3 = new Web3(provider);
const oracleSrc=(name,params)=>`pragma solidity ^0.4.24; contract ${name} { struct Req { function (uint, uint) external returns (bool) cb; } Req[] reqs; function query_service(${params} function (uint, uint) external returns (bool) cb) external returns (uint) { reqs.push(Req(cb)); return reqs.length - 1; } function respond(uint reqId, uint result) public { require(reqId < reqs.length); reqs[reqId].cb(reqId, result); } }`;
function compile(sources){const o=solc.compile({sources},1);const e=(o.errors||[]).filter(x=>x.indexOf(": Error:")!==-1);if(e.length)throw new Error(e.join("\n"));return o.contracts;}
const deploy=(c,from)=>new web3.eth.Contract(JSON.parse(c.interface)).deploy({data:"0x"+c.bytecode}).send({from,gas:6000000});
const TOPIC = web3.utils.sha3("Element_Execution_Completed(uint256)");
(async()=>{
  const [admin,customer,acc1,acc2]=await web3.eth.getAccounts();
  const o1=await deploy(compile({"o1.sol":oracleSrc("Assess_Loan_Risk_Oracle","uint a, uint b,")})["o1.sol:Assess_Loan_Risk_Oracle"],admin);
  const o2=await deploy(compile({"o2.sol":oracleSrc("Appraise_Property_Oracle","uint c,")})["o2.sol:Appraise_Property_Oracle"],admin);
  let src=fs.readFileSync(path.join(__dirname,"contract","Oracle_Wrapper.sol"),"utf8").replace(/\bre\s*\r?\n\s*turns\b/g,"returns").replace(/Assess_\s*\r?\n\s*Loan_Risk_callbak/g,"Assess_Loan_Risk_callbak").replace(/0xd57c5778845f96d0f57d3ef42ef3792e3b53c621/gi,o1.options.address).replace(/0xa7a83af9401a95915d4dd63b28f4966502495767/gi,o2.options.address);
  const comp=compile({"main.sol":src}); const mainC=comp["main.sol:BPM17_Running_Example_Contract"], wlC=comp["main.sol:BPM17_Running_Example_WorkList"];
  const rows=[["case_id","scenario","event_seq","activity","element_id","block","log_index","tx","tx_step","timestamp"]];
  const state=[["case_id","scenario","tx_step","tx","marking_after","marking_bits","element_events_in_tx_order"]];
  const bits=m=>Object.entries({2:"start->Enter",64:"after Enter",128:"risk ready",512:"appraise ready",4:"risk done",1024:"appraise done",256:"elig ready",8:"xor1",16:"to ConfReq",32:"not eligible",16384:"conf ready",2048:"conf done",4096:"to accepted",8192:"to rejected"}).filter(([b])=>(m&Number(b))!==0).map(([b,n])=>n).join("|")||"none";
  let seq=1; const summary={seed:SEED,n:N,scenarios:{},stuck:0,variants:{}};
  for(let i=0;i<N;i++){
    const r=rand(); const scenario = r<0.5?"eligible_confirm":(r<0.75?"eligible_decline":"not_eligible");
    const inst=await deploy(mainC,admin); const addr=inst.options.address;
    const wl=new web3.eth.Contract(JSON.parse(wlC.interface), await inst.methods.getWorkListAddress().call());
    const txs=[];
    const run=async(label,fn)=>{const rc=await fn(); const logs=(await web3.eth.getPastLogs({fromBlock:rc.blockNumber,toBlock:rc.blockNumber,address:addr,topics:[TOPIC]})).filter(l=>l.transactionHash===rc.transactionHash).sort((a,b)=>a.logIndex-b.logIndex);
      const m=web3.utils.hexToNumber(await web3.eth.getStorageAt(addr,0)); const blk=await web3.eth.getBlock(rc.blockNumber);
      for(const l of logs){const id=Number(web3.utils.hexToNumber(l.data)); rows.push([addr,scenario,seq++,NAMES[id]||("Element "+id),id,l.blockNumber,l.logIndex,l.transactionHash,label,new Date(Number(blk.timestamp)*1000).toISOString()]);}
      state.push([addr,scenario,label,rc.transactionHash,m,bits(m),logs.map(l=>Number(web3.utils.hexToNumber(l.data))).join(" ")]); txs.push(label);};
    await run("enter",()=>wl.methods.Enter_Loan_Application_callback(0,rnd(1000,9000),rnd(50000,300000),rnd(50000,300000)).send({from:customer,gas:3000000}));
    const risk=rnd(50,100); const prop = scenario==="not_eligible"? rnd(risk+1,150) : rnd(10,risk);
    const steps=[["risk",()=>o1.methods.respond(i,risk).send({from:acc1,gas:3000000})],["appraise",()=>o2.methods.respond(i,prop).send({from:acc2,gas:3000000})]];
    if(rand()<0.5) steps.reverse(); for(const [l,f] of steps) await run(l,f);
    if(scenario!=="not_eligible") await run("confirm",()=>wl.methods.Confirm_Acceptance_callback(0, scenario==="eligible_confirm").send({from:customer,gas:3000000}));
    const final=web3.utils.hexToNumber(await web3.eth.getStorageAt(addr,0));
    const caseEvents=rows.filter(x=>x[0]===addr).map(x=>x[4]).join(">");
    summary.scenarios[scenario]=(summary.scenarios[scenario]||0)+1; summary.variants[scenario+" : "+caseEvents]=(summary.variants[scenario+" : "+caseEvents]||0)+1;
    if(final!==0) summary.stuck++; state.push([addr,scenario,"final","",final,bits(final),""]);
  }
  const csv=a=>a.map(r=>r.map(v=>`"${String(v).replace(/"/g,'""')}"`).join(",")).join("\n");
  fs.writeFileSync(path.join(__dirname,"data","event_log_seed2026.csv"),csv(rows)); fs.writeFileSync(path.join(__dirname,"data","state_trace.csv"),csv(state));
  summary.versions={node:process.version,solc:solc.version(),ganache:require(path.join(process.env.HOME,"gw","node_modules","ganache","package.json")).version};
  fs.writeFileSync(path.join(__dirname,"data","run_summary.json"),JSON.stringify(summary,null,1)); console.log(JSON.stringify(summary,null,1));
})().catch(e=>{console.error(e);process.exit(1);});
