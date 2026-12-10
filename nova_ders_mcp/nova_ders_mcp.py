import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import websockets
from pypdf import PdfReader

OPTIONS = Path("/data/options.json")  # HA add-on ayarları
PDF_DIR = Path(__file__).parent / "pdfs"
ENDPOINT = "wss://api.xiaozhi.me/mcp/?token="

books = {}  # dosya adı -> sayfa metinleri listesi


def token():
    if os.environ.get("XIAOZHI_TOKEN"):
        return os.environ["XIAOZHI_TOKEN"]
    if OPTIONS.exists():
        return json.loads(OPTIONS.read_text())["token"]
    return subprocess.run(
        ["security", "find-generic-password", "-s", "xiaozhi-mcp-nova", "-w"],
        capture_output=True, text=True, check=True).stdout.strip()


def drive_folder():
    if OPTIONS.exists():
        return json.loads(OPTIONS.read_text())["drive_klasoru"]
    return os.environ.get("DRIVE_KLASORU", "")


def sync_drive():
    if not drive_folder():
        return
    try:
        import gdown
        gdown.download_folder(drive_folder(), output=str(PDF_DIR), quiet=True)
    except Exception as e:
        print("Drive senkronu başarısız, yerel PDF'ler kullanılıyor:", e, file=sys.stderr)


def load_books():
    books.clear()
    for pdf in sorted(PDF_DIR.rglob("*.pdf")):
        try:
            books[pdf.stem] = [p.extract_text() or "" for p in PdfReader(pdf).pages]
        except Exception as e:
            print(f"{pdf.name} okunamadı:", e, file=sys.stderr)


def norm(s):
    return s.replace("İ", "i").replace("I", "ı").casefold().replace("ı", "i")


def find_book(name):
    hits = [b for b in books if norm(name) in norm(b)]
    return hits[0] if len(hits) == 1 else None, hits


def find_page(pages, printed):
    # Kitabın basılı sayfa numarası PDF sırasından farklı olabilir: sayfanın üst/alt satırlarında numarayı ara
    for i, text in enumerate(pages):
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        if str(printed) in lines[:3] + lines[-3:]:
            return i
    return printed - 1 if 0 < printed <= len(pages) else None


def list_books(_):
    if not books:
        return "Henüz hiç ders belgesi yok."
    return "\n".join(f"{b} ({len(p)} sayfa)" for b, p in books.items())


def read_page(args):
    book, hits = find_book(args.get("belge", ""))
    if not book:
        return f"Belge bulunamadı veya birden fazla eşleşti: {hits or list(books)}"
    pages = books[book]
    i = find_page(pages, int(args.get("sayfa", 0)))
    if i is None:
        return f"{book} içinde bu sayfa yok (toplam {len(pages)} sayfa)."
    text = pages[i].strip() or "(Bu sayfada okunabilir metin yok; taranmış resim olabilir.)"
    return f"[{book} – PDF sayfa {i + 1}]\n{text}"


def search(args):
    q = norm(args.get("sorgu", ""))
    book, _ = find_book(args.get("belge", "")) if args.get("belge") else (None, [])
    results = []
    for b, pages in books.items():
        if book and b != book:
            continue
        for i, text in enumerate(pages):
            t = norm(text)
            pos = t.find(q)
            if q and pos >= 0:
                results.append(f"[{b} – PDF sayfa {i + 1}] …{text[max(0, pos - 150):pos + 350]}…")
    return "\n\n".join(results[:5]) or "Eşleşme bulunamadı."


TOOLS = {
    "ders_belgelerini_listele": (list_books, "Lists the school's course PDFs (textbooks) available to answer student questions.", {}),
    "ders_sayfasi_oku": (read_page, "Returns the text of a page of a course PDF. Use when a student asks about a specific page/question, e.g. 'matematik 24. sayfa 2. soru'.", {
        "belge": {"type": "string", "description": "Course or file name, e.g. 'matematik'"},
        "sayfa": {"type": "integer", "description": "Page number the student said"},
    }),
    "ders_belgesinde_ara": (search, "Searches course PDFs for a word or phrase and returns matching passages with page numbers.", {
        "sorgu": {"type": "string", "description": "Text to search for"},
        "belge": {"type": "string", "description": "Optional course or file name to limit the search"},
    }),
}


def handle(msg):
    method, mid = msg.get("method"), msg.get("id")
    if mid is None:
        return None
    if method == "initialize":
        result = {"protocolVersion": msg.get("params", {}).get("protocolVersion", "2024-11-05"),
                  "capabilities": {"tools": {}},
                  "serverInfo": {"name": "nova-ders-belgeleri", "version": "1.0"}}
    elif method == "tools/list":
        result = {"tools": [{"name": n, "description": d,
                             "inputSchema": {"type": "object", "properties": p,
                                             "required": [k for k in p if k != "belge" or n == "ders_sayfasi_oku"]}}
                            for n, (_, d, p) in TOOLS.items()]}
    elif method == "tools/call":
        name = msg["params"]["name"]
        if name not in TOOLS:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Bilinmeyen tool: {name}"}}
        try:
            text, err = TOOLS[name][0](msg["params"].get("arguments") or {}), False
        except Exception as e:
            text, err = f"Hata: {e}", True
        result = {"content": [{"type": "text", "text": text}], "isError": err}
    elif method == "ping":
        result = {}
    else:
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Desteklenmiyor: {method}"}}
    return {"jsonrpc": "2.0", "id": mid, "result": result}


async def main():
    url = ENDPOINT + token()
    delay = 1
    while True:
        try:
            async with websockets.connect(url, ping_interval=20) as ws:
                print("xiaozhi'ye bağlandı", file=sys.stderr)
                delay = 1
                async for raw in ws:
                    msg = json.loads(raw)
                    print("<-", msg.get("method"), file=sys.stderr)
                    reply = handle(msg)
                    if reply:
                        await ws.send(json.dumps(reply, ensure_ascii=False))
        except Exception as e:
            print(f"Bağlantı koptu ({e}), {delay} sn sonra tekrar", file=sys.stderr)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60)


def self_test():
    books.clear()
    books["Matematik 9"] = ["kapak", "giriş\n1", "x + 2 = 5\n2. soru: x kaç?\n24"]
    assert find_page(books["Matematik 9"], 24) == 2
    assert find_page(books["Matematik 9"], 1) == 1
    assert "2. soru" in read_page({"belge": "matematik", "sayfa": 24})
    assert "PDF sayfa 3" in search({"sorgu": "x kaç"})
    r = handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                "params": {"name": "ders_sayfasi_oku", "arguments": {"belge": "MATEMATİK", "sayfa": 24}}})
    assert not r["result"]["isError"] and "x + 2" in r["result"]["content"][0]["text"]
    assert len(handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]) == 3
    print("self-test OK")


if __name__ == "__main__":
    if "--test" in sys.argv:
        self_test()
    else:
        PDF_DIR.mkdir(exist_ok=True)
        if "--no-sync" not in sys.argv:
            sync_drive()
        load_books()
        print(f"{len(books)} belge yüklendi: {list(books)}", file=sys.stderr)
        asyncio.run(main())
