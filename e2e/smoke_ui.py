import asyncio, io, zipfile, sys
from playwright.async_api import async_playwright
import os
B=os.getenv("DEPAI_URL","http://localhost:8000")
os.makedirs("/tmp/qa",exist_ok=True)
errs=[]
async def main():
    async with async_playwright() as p:
        br=await p.chromium.launch()
        ctx=await br.new_context(viewport={"width":1366,"height":860})
        pg=await ctx.new_page()
        pg.on("console", lambda m: m.type=="error" and errs.append(m.text))
        pg.on("pageerror", lambda e: errs.append(str(e)))
        await pg.goto(B+"/register"); await pg.wait_for_timeout(800)
        await pg.screenshot(path="/tmp/qa/01-register.png")
        import random; em=f"qa{random.randint(1,10**9)}@depai.dev"
        await pg.fill("#name","Tester"); await pg.fill("#email",em); await pg.fill("#pw","rahasia123")
        await pg.click("button:has-text('Daftar')"); await pg.wait_for_timeout(1500)
        await pg.screenshot(path="/tmp/qa/02-landing.png")
        # settings: save key
        await pg.goto(B+"/settings"); await pg.wait_for_timeout(1000)
        await pg.fill("input[aria-label='OpenRouter API Key']","sk-or-v1-test-valid-key")
        await pg.click("button:has-text('Save API Key')"); await pg.wait_for_timeout(1500)
        await pg.screenshot(path="/tmp/qa/03-settings.png", full_page=True)
        # chat
        await pg.goto(B+"/"); await pg.wait_for_timeout(1200)
        await pg.fill("textarea[aria-label='Pesan']","CODE_DEMO tolong")
        await pg.keyboard.press("Enter"); await pg.wait_for_timeout(3000)
        await pg.screenshot(path="/tmp/qa/04-chat.png")
        # search mode
        await pg.click("button[title='Search Mode']"); await pg.wait_for_timeout(300)
        await pg.fill("textarea[aria-label='Pesan']","berita AI terbaru")
        await pg.keyboard.press("Enter"); await pg.wait_for_timeout(4000)
        await pg.screenshot(path="/tmp/qa/05-search.png")
        # project from zip
        buf=io.BytesIO(); z=zipfile.ZipFile(buf,"w"); z.writestr("demo/app.py","print('hi')\n"); z.writestr("demo/README.md","# Demo\n"); z.close()
        open("/tmp/qa/demo.zip","wb").write(buf.getvalue())
        await pg.goto(B+"/projects"); await pg.wait_for_timeout(800)
        await pg.set_input_files("input[accept='.zip,.rar,.7z']","/tmp/qa/demo.zip"); await pg.wait_for_timeout(2500)
        await pg.screenshot(path="/tmp/qa/06-workspace.png")
        await pg.click("button:has-text('app.py')"); await pg.wait_for_timeout(800)
        await pg.click(".cm-content"); await pg.keyboard.press("End"); await pg.keyboard.type("\nprint('edit')")
        await pg.click("button:has-text('Simpan')"); await pg.wait_for_timeout(1200)
        await pg.screenshot(path="/tmp/qa/07-editor.png")
        await pg.click("button:has-text('Diff')"); await pg.wait_for_timeout(800)
        await pg.screenshot(path="/tmp/qa/08-diff.png"); await pg.keyboard.press("Escape")
        await pg.click("button:has-text('Terminal')"); await pg.wait_for_timeout(500)
        await pg.fill("input[aria-label='Perintah terminal']","python3 app.py"); await pg.keyboard.press("Enter"); await pg.wait_for_timeout(2000)
        await pg.screenshot(path="/tmp/qa/09-terminal.png")
        await pg.click("button:has-text('Change Log')"); await pg.wait_for_timeout(800)
        await pg.screenshot(path="/tmp/qa/10-changes.png")
        url=pg.url
        # agent computer mode in project
        pid=url.rsplit("/",1)[1]
        await pg.goto(B+f"/?project={pid}"); await pg.wait_for_timeout(1200)
        await pg.fill("textarea[aria-label='Pesan']","AGENT_WRITE buat file"); await pg.keyboard.press("Enter"); await pg.wait_for_timeout(5000)
        await pg.screenshot(path="/tmp/qa/11-computer.png")
        await pg.fill("textarea[aria-label='Pesan']","AGENT_RM hapus"); await pg.keyboard.press("Enter"); await pg.wait_for_timeout(4000)
        await pg.screenshot(path="/tmp/qa/12-approval.png")
        await pg.goto(B+"/models"); await pg.wait_for_timeout(1200); await pg.screenshot(path="/tmp/qa/13-models.png")
        await pg.goto(B+"/files"); await pg.wait_for_timeout(1000); await pg.screenshot(path="/tmp/qa/14-files.png")
        # dark + mobile
        m=await br.new_context(viewport={"width":375,"height":780}, storage_state=await ctx.storage_state(), color_scheme="dark")
        mp=await m.new_page(); mp.on("pageerror", lambda e: errs.append(str(e)))
        await mp.goto(B+"/"); await mp.wait_for_timeout(1200); await mp.screenshot(path="/tmp/qa/15-m-landing.png")
        await mp.click("button[aria-label='Buka sidebar']"); await mp.wait_for_timeout(600); await mp.screenshot(path="/tmp/qa/16-m-sidebar.png")
        await mp.goto(url); await mp.wait_for_timeout(1500); await mp.screenshot(path="/tmp/qa/17-m-workspace.png")
        await br.close()
    print("ERRORS:", errs)
asyncio.run(main())
