import assert from "node:assert/strict";
import { chromium } from "playwright";
import { readFile, mkdir } from "node:fs/promises";
import { createServer } from "node:http";
import { once } from "node:events";
import { extname } from "node:path";

const server = createServer(async (req,res) => {
  const path = new URL(req.url, "http://localhost").pathname;
  if (!path.startsWith("/relaysill/")) return res.writeHead(404).end();
  const file = "docs/" + path.slice(11) + (path.endsWith("/") ? "index.html" : "");
  try {
    const bytes = await readFile(file);
    const type = {".html":"text/html",".css":"text/css",".js":"text/javascript",".json":"application/json",".png":"image/png"}[extname(file)];
    res.writeHead(200,{"Content-Type":type}).end(bytes);
  } catch { res.writeHead(404).end(); }
});
server.listen(0,"127.0.0.1");
await once(server,"listening");
const base = process.argv[2] || "http://127.0.0.1:" + server.address().port + "/relaysill/";
const out = process.argv[2] ? "artifacts/live" : "artifacts/public";
await mkdir(out,{recursive:true});
const browser = await chromium.launch({executablePath:process.env.RELAYSILL_CHROME});
try {
  const page = await browser.newPage({bypassCSP:false,reducedMotion:"reduce"});
  page.setDefaultTimeout(8000);
  const errors=[];
  page.on("pageerror",e=>errors.push(e.message));
  page.on("response",r=>{if(r.status()>=400) errors.push(r.status()+" "+r.url());});
  const snap = async (name,width) => {
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),width,name);
    await page.screenshot({path:out+"/"+name+"-"+width+".png"});
  };
  for(const width of [375,768,1024,1440,1920]) {
    await page.setViewportSize({width,height:960});
    const response=await page.goto(base);
    assert.equal(response.status(),200);
    assert(await page.locator("img").evaluate(i=>i.naturalWidth>0));
    await snap("home",width);
    await page.getByText("Install",{exact:true}).click();
    await page.reload();
    await page.getByText("Open an investigation",{exact:true}).waitFor();
    await snap("install",width);
    await page.goto(base+"demo/");
    await page.reload();
    await page.getByRole("heading",{name:"Hazel Toolworks"}).waitFor();
    await snap("demo",width);
    await page.getByRole("button",{name:"SO-4817",exact:true}).click();
    await page.locator("summary").first().click();
    await page.getByText("Original event",{exact:true}).first().waitFor();
    await page.locator("summary").first().click();
    for(let i=0;i<5;i++) {
      await page.selectOption("#scenario",{index:i});
      assert.equal(await page.locator("#inspect [aria-live] tr").nth(2).locator("td").nth(1).innerText(),String([0,10,30,15,0][i]));
    }
    await page.selectOption("#replay","earlier");
    await page.getByText(/15 of 50 units/).waitFor();
    await page.selectOption("#feed","failure");
    assert.match(await page.locator("#health").innerText(),/failed/);
    await page.selectOption("#type","Inventory variance");
    await page.getByText(/physical count reported/).waitFor();
    await page.fill("#query","missing");
    await page.getByText("No matching exceptions").waitFor();
    await page.fill("#query","HX90");
    await page.locator("#rows button").click();
    assert.equal(await page.locator("#journal li").count(),4);
    for (const action of ["approve","return"]) {
      await page.click("#"+action);
      assert.match(await page.locator("output").innerText(),new RegExp(action));
    }
    await page.click("#reset");
    assert.equal(await page.locator("output").innerText(),"Simulation pending");
    await page.getByRole("heading",{name:"Hazel Toolworks"}).waitFor();
  }
  assert.deepEqual(errors,[]);
  const audit=await browser.newPage({bypassCSP:true});
  for (const path of ["","demo/","install.html"]) {
    await audit.goto(base+path);
    if(path) await audit.waitForLoadState("networkidle");
    await audit.addScriptTag({path:"node_modules/axe-core/axe.min.js"});
    const violations=await audit.evaluate(async()=>(await window.axe.run({runOnly:{type:"tag",values:["wcag2a","wcag2aa","wcag21a","wcag21aa"]}})).violations.map(v=>v.id));
    assert.deepEqual(violations,[],path);
  }
  console.log("Three public pages, five widths, recorded variants, replay, review, reset and axe checks passed.");
} finally { await browser.close(); server.close(); }
