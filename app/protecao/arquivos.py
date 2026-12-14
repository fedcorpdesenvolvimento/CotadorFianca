"""Conferência de arquivos enviados ao portal (ou baixados das seguradoras).

O servidor nunca abre nem executa os documentos: guarda os bytes e os entrega para download. O risco é de quem
baixa e abre o arquivo no computador. Por isso:

1. Lista de PERMITIDOS por tela (PDF, JPG, PNG, XLSX, CSV), nunca lista de proibidos.
2. O tipo vale pelo CONTEÚDO (os primeiros bytes), não pelo nome nem pelo que o navegador informa: um
   executável renomeado para .pdf é recusado.
3. Executáveis e scripts (.exe, .msi, .bat, .js, .vbs, .ps1, .lnk, .iso...) são recusados mesmo escondidos
   num nome duplo ("nota.pdf.exe", "nota.exe.pdf").
4. PDF com conteúdo ativo é recusado: JavaScript, comando para abrir programa, arquivo embutido, mídia
   embutida. Os fluxos compactados (FlateDecode) também são lidos, até um limite de tamanho.
   Limite conhecido: num PDF criptografado o conteúdo dos fluxos não é lido.
5. Planilha .xlsx só sem macro e sem tamanho absurdo depois de descompactada.
"""

from __future__ import annotations

import io
import re
import zipfile
import zlib

PDF, PNG, JPEG, XLSX, CSV = "pdf", "png", "jpeg", "xlsx", "csv"
MIMES = {PDF: "application/pdf", PNG: "image/png", JPEG: "image/jpeg",
         XLSX: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", CSV: "text/csv"}
EXTENSOES = {".pdf": PDF, ".png": PNG, ".jpg": JPEG, ".jpeg": JPEG, ".xlsx": XLSX, ".csv": CSV}

# Só para a mensagem e para o nome duplo: o que vale é a lista de permitidos acima
EXTENSOES_PERIGOSAS = frozenset({
    ".exe", ".msi", ".msp", ".bat", ".cmd", ".scr", ".pif", ".cpl", ".dll", ".sys", ".drv", ".ocx",
    ".js", ".jse", ".vbs", ".vbe", ".wsf", ".wsh", ".ps1", ".psm1", ".hta", ".lnk", ".url", ".reg", ".inf",
    ".jar", ".apk", ".app", ".dmg", ".pkg", ".deb", ".rpm", ".sh", ".iso", ".img", ".vhd", ".vhdx",
    ".docm", ".xlsm", ".xltm", ".xlam", ".pptm", ".ppam", ".dotm", ".appx", ".msix", ".chm", ".scf", ".svg",
    ".html", ".htm", ".xhtml", ".mht", ".mhtml",
})

# Assinaturas de executáveis e de formatos que não são documento
_ASSINATURAS_EXECUTAVEIS = (
    (b"MZ", "programa do Windows (.exe/.dll)"),
    (b"\x7fELF", "programa do Linux"),
    (b"\xcf\xfa\xed\xfe", "programa do macOS"), (b"\xce\xfa\xed\xfe", "programa do macOS"),
    (b"\xca\xfe\xba\xbe", "programa do macOS ou Java"),
    (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "instalador (.msi) ou documento antigo do Office com macro"),
    (b"#!", "script"),
    (b"L\x00\x00\x00\x01\x14\x02\x00", "atalho do Windows (.lnk)"),
)

MAX_DESCOMPACTADO = 50 * 1024 * 1024    # PDF: leitura dos fluxos compactados
MAX_FLUXOS = 5000
MAX_XLSX_DESCOMPACTADO = 100 * 1024 * 1024
MAX_XLSX_ARQUIVOS = 10000

# Nomes do PDF que indicam conteúdo ativo
NOMES_ATIVOS_PDF = {
    "/JavaScript": "JavaScript", "/JS": "JavaScript", "/Launch": "comando para abrir programa",
    "/EmbeddedFile": "arquivo embutido", "/EmbeddedFiles": "arquivo embutido", "/RichMedia": "mídia embutida",
    "/ImportData": "importação de dados", "/GoToE": "link para arquivo embutido",
}
_NOME_PDF = re.compile(rb"/[^\s/<>\[\]()%{}]+")
_HEX = re.compile(r"#([0-9A-Fa-f]{2})")
_FLUXO = re.compile(rb"stream\r?\n")


class ArquivoRecusado(ValueError):
    """Mensagem pronta para mostrar ao usuário."""


def _rotulo(tipos: set[str]) -> str:
    nomes = {PDF: "PDF", PNG: "PNG", JPEG: "JPG", XLSX: "XLSX", CSV: "CSV"}
    return ", ".join(nomes[t] for t in sorted(tipos, key=list(nomes).index))


def tipo_pelo_conteudo(conteudo: bytes) -> str | None:
    """pdf, png, jpeg, xlsx (zip), csv (texto) ou None."""
    if conteudo.startswith(b"\x89PNG\r\n\x1a\n"):
        return PNG
    if conteudo.startswith(b"\xff\xd8\xff"):
        return JPEG
    if b"%PDF-" in conteudo[:1024] and not conteudo.startswith(b"MZ"):
        return PDF
    if conteudo.startswith(b"PK\x03\x04"):
        return XLSX
    if b"\x00" not in conteudo[:8192]:
        return CSV
    return None


def _executavel(conteudo: bytes) -> str | None:
    return next((descricao for assinatura, descricao in _ASSINATURAS_EXECUTAVEIS if conteudo.startswith(assinatura)),
                None)


def _nomes_ativos(dados: bytes) -> set[str]:
    achados = set()
    for bruto in _NOME_PDF.findall(dados):
        nome = _HEX.sub(lambda m: chr(int(m.group(1), 16)), bruto.decode("latin-1"))  # /J#61vaScript
        if nome in NOMES_ATIVOS_PDF:
            achados.add(NOMES_ATIVOS_PDF[nome])
    return achados


def conteudo_ativo_pdf(conteudo: bytes) -> set[str]:
    """O que o PDF tem de conteúdo ativo (vazio = nada encontrado)."""
    achados = _nomes_ativos(conteudo)
    orcamento = MAX_DESCOMPACTADO
    for n, inicio in enumerate(_FLUXO.finditer(conteudo)):
        if n >= MAX_FLUXOS or orcamento <= 0:
            break
        fim = conteudo.find(b"endstream", inicio.end())
        if fim < 0:
            break
        try:
            descompactado = zlib.decompressobj().decompress(conteudo[inicio.end():fim], orcamento)
        except zlib.error:
            continue   # fluxo não compactado com Flate (imagem, fonte...)
        orcamento -= len(descompactado)
        achados |= _nomes_ativos(descompactado)
    return achados


def conferir_pdf(conteudo: bytes) -> None:
    """Recusa o que não é PDF ou é PDF com conteúdo ativo."""
    if _executavel(conteudo) or tipo_pelo_conteudo(conteudo) != PDF:
        raise ArquivoRecusado("O arquivo não é um PDF válido.")
    ativos = conteudo_ativo_pdf(conteudo)
    if ativos:
        raise ArquivoRecusado("PDF recusado por segurança: contém " + ", ".join(sorted(ativos)) +
                              ". Peça o documento sem esse conteúdo ou imprima-o em PDF de novo.")


def _conferir_xlsx(conteudo: bytes) -> None:
    try:
        with zipfile.ZipFile(io.BytesIO(conteudo)) as pacote:
            itens = pacote.infolist()
            nomes = {i.filename for i in itens}
            if len(itens) > MAX_XLSX_ARQUIVOS or sum(i.file_size for i in itens) > MAX_XLSX_DESCOMPACTADO:
                raise ArquivoRecusado("Planilha recusada: tamanho fora do normal depois de descompactada.")
            if "[Content_Types].xml" not in nomes or "xl/workbook.xml" not in nomes:
                raise ArquivoRecusado("O arquivo não é uma planilha .xlsx válida.")
            if any(n.lower().endswith("vbaproject.bin") or n.lower().startswith("xl/activex/") for n in nomes):
                raise ArquivoRecusado("Planilha recusada por segurança: contém macro. Salve como .xlsx comum.")
            tipos = pacote.read("[Content_Types].xml").lower()
            if b"macroenabled" in tipos or b"vbaproject" in tipos:
                raise ArquivoRecusado("Planilha recusada por segurança: contém macro. Salve como .xlsx comum.")
    except zipfile.BadZipFile as exc:
        raise ArquivoRecusado("O arquivo não é uma planilha .xlsx válida.") from exc


def conferir(nome_arquivo: str | None, conteudo: bytes, permitidos: set[str], max_bytes: int | None = None) -> str:
    """Confere o arquivo e devolve o tipo real (pdf, png, jpeg, xlsx ou csv). Recusa com `ArquivoRecusado`."""
    aceitos = _rotulo(permitidos)
    nome = (nome_arquivo or "").strip().lower()
    partes = nome.rsplit("/", 1)[-1].rsplit("\\", 1)[-1].split(".")
    extensoes = {"." + p.strip() for p in partes[1:][-2:]}   # "nota.pdf.exe" e "nota.exe.pdf"
    if not conteudo:
        raise ArquivoRecusado("O arquivo está vazio.")
    if max_bytes and len(conteudo) > max_bytes:
        raise ArquivoRecusado(f"Arquivo maior que {max_bytes // (1024 * 1024)} MB.")
    perigosas = extensoes & EXTENSOES_PERIGOSAS
    descricao = _executavel(conteudo)
    if perigosas or descricao:
        motivo = descricao or f"extensão {sorted(perigosas)[0]}"
        raise ArquivoRecusado(f"Arquivo recusado por segurança ({motivo}). Programas, scripts, instaladores e "
                              f"arquivos com macro não são aceitos. Envie só {aceitos}.")
    esperado = EXTENSOES.get("." + partes[-1]) if len(partes) > 1 else None
    if esperado is None or esperado not in permitidos:
        raise ArquivoRecusado(f"Tipo de arquivo não aceito. Envie só {aceitos}.")
    real = tipo_pelo_conteudo(conteudo)
    if real != esperado:
        raise ArquivoRecusado(f"O conteúdo do arquivo não corresponde à extensão .{partes[-1]}. Envie só {aceitos}.")
    if real == PDF:
        conferir_pdf(conteudo)
    elif real == XLSX:
        _conferir_xlsx(conteudo)
    return real
