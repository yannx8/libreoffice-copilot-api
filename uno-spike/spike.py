"""UNO spike: isolated headless soffice, edit ONE paragraph of an ODT, save, export PDF."""
import os, subprocess, tempfile, time, uno, zipfile
from com.sun.star.beans import PropertyValue
here = os.path.dirname(os.path.abspath(__file__))
def pv(**k): return tuple(PropertyValue(n, 0, v, 0) for n, v in k.items())
url = lambda f: uno.systemPathToFileUrl(os.path.join(here, f))
prof = tempfile.mkdtemp(prefix="lo-profile-"); pipe = f"spike{os.getpid()}"
t = time.time()
p = subprocess.Popen(["soffice", f"-env:UserInstallation=file://{prof}", "--headless", "--norestore",
  "--nologo", "--nodefault", f"--accept=pipe,name={pipe};urp;"], stderr=subprocess.DEVNULL, start_new_session=True)
try:
    res = uno.getComponentContext().ServiceManager.createInstance("com.sun.star.bridge.UnoUrlResolver")
    for _ in range(120):
        try: ctx = res.resolve(f"uno:pipe,name={pipe};urp;StarOffice.ComponentContext"); break
        except Exception: time.sleep(.5)
    print("connected in %.1fs" % (time.time()-t))
    desk = ctx.ServiceManager.createInstanceWithContext("com.sun.star.frame.Desktop", ctx)
    d = desk.loadComponentFromURL("private:factory/swriter", "_blank", 0, pv(Hidden=True))
    from com.sun.star.text.ControlCharacter import PARAGRAPH_BREAK
    for i, line in enumerate(("First paragraph.", "This are a bad sentence.", "Third paragraph.")):
        if i: d.Text.insertControlCharacter(d.Text.End, PARAGRAPH_BREAK, False)
        d.Text.insertString(d.Text.End, line, False)
    d.storeToURL(url("v1.odt"), pv(FilterName="writer8")); d.close(True)
    d = desk.loadComponentFromURL(url("v1.odt"), "_blank", 0, pv(Hidden=True, MacroExecutionMode=0, UpdateDocMode=0))
    paras = [x for x in d.Text if x.supportsService("com.sun.star.text.Paragraph")]
    paras[1].setString("This is a good sentence.")
    d.storeToURL(url("v2.odt"), pv(FilterName="writer8"))
    d.storeToURL(url("v2.docx"), pv(FilterName="MS Word 2007 XML"))
    d.storeToURL(url("v2.pdf"), pv(FilterName="writer_pdf_Export"))
    d.close(True)
    for f in ("v1.odt", "v2.odt", "v2.docx"):
        d = desk.loadComponentFromURL(url(f), "_blank", 0, pv(Hidden=True, MacroExecutionMode=0))
        print(f, [x.getString() for x in d.Text]); d.close(True)
    for k, ext in (("scalc", "ods"), ("simpress", "odp")):
        d = desk.loadComponentFromURL(f"private:factory/{k}", "_blank", 0, pv(Hidden=True))
        d.storeToURL(url(f"x.{ext}"), ()); d.close(True); print(ext, "ok")
    try: desk.terminate()
    except Exception: pass
finally:
    try: p.wait(10)
    except Exception: pass
    import signal
    try: os.killpg(p.pid, signal.SIGKILL)
    except ProcessLookupError: pass
print("total %.1fs" % (time.time()-t))
