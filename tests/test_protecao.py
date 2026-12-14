"""Regras puras de app/protecao/: roda os casos portáveis de casos_de_teste.json (os mesmos que o Sistema de
Sinistros deve passar quando receber estas regras)."""

import base64
import json
from pathlib import Path

import pytest

from app.protecao import ArquivoRecusado, campo_aceita_link, conferir, ip_real, procurar_link

CASOS = json.loads((Path(__file__).resolve().parents[1] / "app" / "protecao" / "casos_de_teste.json")
                   .read_text(encoding="utf-8"))


@pytest.mark.parametrize("caso", CASOS["ip_real"], ids=lambda c: c["caso"])
def test_ip_real(caso):
    assert ip_real(caso["conexao"], caso["xff"], caso["confiavel"]) == caso["esperado"]


@pytest.mark.parametrize("caso", CASOS["links"], ids=lambda c: c["texto"])
def test_links(caso):
    assert bool(procurar_link(caso["texto"])) is caso["tem_link"], procurar_link(caso["texto"])


@pytest.mark.parametrize("caso", CASOS["campo_aceita_link"], ids=lambda c: c["nome"])
def test_campos_que_aceitam_link(caso):
    assert campo_aceita_link(caso["nome"]) is caso["aceita"]


@pytest.mark.parametrize("caso", CASOS["arquivos"], ids=lambda c: c["caso"])
def test_arquivos(caso):
    conteudo = base64.b64decode(caso["conteudo_base64"])
    if caso["aceito"]:
        assert conferir(caso["nome"], conteudo, set(caso["permitidos"])) == caso["tipo"]
    else:
        with pytest.raises(ArquivoRecusado):
            conferir(caso["nome"], conteudo, set(caso["permitidos"]))


def test_ip_real_aceita_redes_de_proxy_a_mais():
    assert ip_real("10.0.0.5", "200.150.10.20, 198.51.100.9", None, ["198.51.100.0/24"]) == "200.150.10.20"


def test_arquivo_grande_demais():
    with pytest.raises(ArquivoRecusado, match="maior que 1 MB"):
        conferir("a.pdf", b"%PDF-1.4" + b"0" * (1024 * 1024 + 1), {"pdf"}, 1024 * 1024)


def test_pdf_com_bomba_de_compactacao_nao_trava():
    """Um fluxo que descompacta para muito mais que o limite é lido só até o limite."""
    import zlib
    enorme = zlib.compress(b"0" * (80 * 1024 * 1024))
    pdf = b"%PDF-1.4\n1 0 obj\n<< >>\nstream\n" + enorme + b"\nendstream\nendobj\n%%EOF"
    assert conferir("a.pdf", pdf, {"pdf"}) == "pdf"
