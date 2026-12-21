"Entry points for the offline Docker image."
import base64, json, os, signal, socket, subprocess, sys, tempfile, time

SOCK = '/tmp/control.sock'


def serve():
    from playwright.sync_api import sync_playwright
    signal.alarm(3600)
    with sync_playwright() as p, socket.socket(socket.AF_UNIX) as server:
        server.bind(SOCK)
        server.listen()
        browser = p.firefox.launch()
        page = browser.new_page(viewport={'width':1024, 'height':720}, offline=True, accept_downloads=False)
        page.set_default_timeout(5000)
        while True:
            conn, _ = server.accept()
            with conn:
                try:
                    action, arg, screen = json.loads(conn.makefile('rb').read(800000))
                    if action == 'open': page.set_content(arg)
                    elif action == 'click': page.mouse.click(*arg)
                    elif action == 'type': page.keyboard.insert_text(arg)
                    elif action == 'press': page.keyboard.press(arg)
                    if screen: result = {'image':base64.b64encode(page.screenshot(type='jpeg', quality=75)).decode()}
                    else: result = {'text':page.locator('body').inner_text()[:12000]}
                except Exception: result = {'error':True}
                try: conn.sendall(json.dumps(result).encode())
                except BrokenPipeError: pass


def client():
    with socket.socket(socket.AF_UNIX) as conn:
        for _ in range(80):
            try: conn.connect(SOCK); break
            except (FileNotFoundError, ConnectionRefusedError): time.sleep(.1)
        else: raise TimeoutError('Browser not ready')
        conn.sendall(sys.stdin.buffer.read())
        conn.shutdown(socket.SHUT_WR)
        sys.stdout.buffer.write(conn.makefile('rb').read(3000000))


def shell():
    with tempfile.TemporaryFile() as out:
        p = subprocess.Popen(['/bin/sh', '-c', sys.stdin.read()], stdout=out, stderr=out, start_new_session=True)
        try: p.wait(timeout=12)
        except subprocess.TimeoutExpired: print('Timed out')
        finally:
            try: os.killpg(p.pid, signal.SIGKILL)
            except ProcessLookupError: pass
        out.seek(0)
        print(out.read(16000).decode(errors='replace'))
        print('Exit:', p.wait())


if __name__ == '__main__':
    if len(sys.argv) == 1: serve()
    elif sys.argv[1] == 'client': client()
    elif sys.argv[1] == 'shell': shell()
