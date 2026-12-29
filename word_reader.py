"""Extract Word body text locally without starting Office or executing macros."""
from struct import unpack_from
from zipfile import ZipFile

import olefile
from defusedxml import ElementTree

LIMIT = 6_000_000


def docx_text(stream):
    with ZipFile(stream) as archive:
        part = archive.getinfo("word/document.xml")
        if part.file_size > 16 * 1024 * 1024:
            raise ValueError("Word document body too large")
        with archive.open(part) as xml:
            parts = []
            hidden = 0
            for event, element in ElementTree.iterparse(xml, events=("start", "end")):
                tag = element.tag.rsplit("}", 1)[-1]
                graphic = tag in {"drawing", "pict", "object", "txbxContent", "AlternateContent"}
                if event == "start":
                    hidden += graphic
                    continue
                if hidden:
                    hidden -= graphic
                elif tag == "t":
                    parts.append(element.text or "")
                elif tag in {"br", "p", "tab", "cr"}:
                    parts.append("\n" if tag != "tab" else "\t")
                element.clear()
    return "".join(parts)[:LIMIT]


def doc_text(stream):
    # MS-DOC Word 97–2003. Read only the main story using the CLX piece table.
    with olefile.OleFileIO(stream) as doc:
        word = doc.openstream("WordDocument").read()
        flags = unpack_from("<H", word, 10)[0]
        if word[:2] != b"\xec\xa5" or flags & 0x8100:
            raise ValueError("Encrypted or unsupported Word document")
        table = doc.openstream("1Table" if flags & 0x200 else "0Table").read()
    length = min(LIMIT, unpack_from("<I", word, 76)[0])
    offset, size = unpack_from("<II", word, 418)
    clx = table[offset:offset+size]
    pos = 0
    while clx[pos] == 1:
        pos += 3 + unpack_from("<H", clx, pos+1)[0]
    if clx[pos] != 2:
        raise ValueError("Missing piece table")
    size = unpack_from("<I", clx, pos+1)[0]
    pieces = clx[pos+5:pos+5+size]
    count, remainder = divmod(size-4, 12)
    if len(pieces) != size or remainder or not 0 < count <= 200000:
        raise ValueError("Invalid piece table")
    chunks = []
    for i in range(count):
        start, end = unpack_from("<II", pieces, i*4)
        if start >= length:
            break
        if end <= start:
            raise ValueError("Invalid character range")
        fc = unpack_from("<I", pieces, 4*(count+1)+8*i+2)[0]
        compressed = bool(fc & 0x40000000)
        base = (fc & 0x3fffffff) // (2 if compressed else 1)
        stop = base + (min(end, length)-start)*(1 if compressed else 2)
        if stop > len(word):
            raise ValueError("Invalid text location")
        chunks.append(word[base:stop].decode("cp1252" if compressed else "utf-16-le", errors="replace"))
    return "".join(chunks).replace("\r", "\n").replace("\x07", "\t")


def read_word(stream, ext):
    try:
        text = docx_text(stream) if ext == ".docx" else doc_text(stream)
    except Exception as exc:
        raise ValueError("Word 无法解析，请检查文件是否损坏、加密或正文过大，也可另存为 DOCX 后重试。") from exc
    if not text.strip():
        raise ValueError("Word 没有可提取的正文，请粘贴论文方法部分。")
    return text
