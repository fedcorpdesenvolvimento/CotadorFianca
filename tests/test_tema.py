"""Tema visual parametrizável (docs/PADRAO_VISUAL.md): contrato dos temas, /tema.css e nenhuma cor fixa nas telas."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from app import tema
from app.config import get_settings

RAIZ = Path(__file__).resolve().parent.parent / "app"
TEMAS = sorted(p.stem for p in tema.PASTA_TEMAS.glob("*.json"))
# #rgb, #rrggbb ou #rrggbbaa que não seja entidade HTML (&#x...;) nem parte de âncora/seletor (#conteudo)
COR_FIXA = re.compile(r"(?<![&\w])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3})(?![\w-])|\brgba?\(")


def test_ha_o_tema_padrao_e_o_exemplo():
    assert tema.TEMA_PADRAO in TEMAS and "fedcorp-noite" in TEMAS


@pytest.mark.parametrize("nome", TEMAS)
def test_cada_tema_cumpre_o_contrato_sem_avisos(nome):
    dados = json.loads((tema.PASTA_TEMAS / f"{nome}.json").read_text(encoding="utf-8"))
    for grupo, chaves in (("cores", tema.CORES), ("fontes", tema.FONTES), ("medidas", tema.MEDIDAS),
                          ("logos", tema.LOGOS)):
        faltando = set(chaves) - set(dados.get(grupo, {}))
        assert not faltando, f"{nome}: {grupo} sem {sorted(faltando)}"
    t = tema.carregar(nome)
    assert t.avisos == (), t.avisos
    for chave in tema.LOGOS:  # o arquivo do logo existe
        assert (RAIZ / "static" / t.logos[chave]).is_file(), (nome, chave)


def test_temas_tem_as_mesmas_extras():
    """Variáveis próprias do sistema (extras) existem em todos os temas, senão a tela fica sem a cor."""
    extras = {n: set(tema.carregar(n).extras) for n in TEMAS}
    assert len({frozenset(v) for v in extras.values()}) == 1, extras


def test_css_gerado_tem_as_variaveis_do_contrato():
    css = tema.carregar("fedcorp").css
    for k in tema.CORES:
        assert f"--cor-{k}:" in css
    for k in tema.FONTES:
        assert f"--fonte-{k}:" in css
    for k in tema.MEDIDAS:
        assert f"--{k}:" in css
    assert "--cor-primaria: #104d7f;" in css and "--painel-VENCIDO:" in css


@pytest.mark.parametrize("valor", [
    "red;} body{background:url(https://x)}", "url(javascript:alert(1))", "#104d7f; color: red", "</style>",
    "expression(alert(1))", "@import 'x'", 42, None,
])
def test_valor_suspeito_ou_invalido_cai_no_padrao(valor):
    base = json.loads((tema.PASTA_TEMAS / "fedcorp.json").read_text(encoding="utf-8"))
    dados = json.loads(json.dumps(base))
    dados["cores"]["primaria"] = valor
    dados["medidas"]["sombra"] = valor
    t = tema.montar(dados, "teste", base)
    assert t.cores["primaria"] == base["cores"]["primaria"]
    assert t.medidas["sombra"] == base["medidas"]["sombra"]
    assert any("primaria" in a for a in t.avisos)
    assert "url(" not in t.css and "</" not in t.css


def test_cor_com_formato_errado_cai_no_padrao():
    base = json.loads((tema.PASTA_TEMAS / "fedcorp.json").read_text(encoding="utf-8"))
    for valor in ("#12345", "azul", "rgb(1,2,3", "var(--x)"):
        dados = json.loads(json.dumps(base))
        dados["cores"]["erro"] = valor
        assert tema.montar(dados, "teste", base).cores["erro"] == base["cores"]["erro"], valor


def test_logo_e_extra_suspeitos_sao_recusados():
    base = json.loads((tema.PASTA_TEMAS / "fedcorp.json").read_text(encoding="utf-8"))
    dados = json.loads(json.dumps(base))
    dados["logos"]["topo"] = "../../.env"
    dados["extras"] = {"--ok": "#fff", "color": "red", "--x": "red;}"}
    t = tema.montar(dados, "teste", base)
    assert t.logos["topo"] == base["logos"]["topo"]
    assert t.extras == {"--ok": "#fff"}


def test_tema_inexistente_ou_nome_invalido_usa_o_padrao():
    tema.carregar.cache_clear()
    for nome in ("nao-existe", "../config", "FEDCORP"):
        assert tema.carregar(nome).nome == tema.TEMA_PADRAO


def test_pdf_e_email_caem_nas_cores_quando_o_bloco_nao_tem_a_chave():
    t = tema.carregar("fedcorp-noite")
    assert t.cor_pdf("primaria") == "#1a2a42"
    assert t.cor_pdf("borda") == t.cores["borda"]
    assert t.cor_email("texto-suave") == t.cores["texto-suave"]


def test_rota_tema_css_e_paginas_carregam_o_tema(client):
    r = client.get("/tema.css")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/css")
    assert "immutable" in r.headers["cache-control"]
    assert "--cor-primaria:" in r.text
    login = client.get("/login").text
    versao = tema.ativo().versao
    assert f'href="/tema.css?v={versao}"' in login
    assert login.index("/tema.css") < login.index("/static/style.css")


def test_variavel_tema_troca_o_visual(client, monkeypatch):
    monkeypatch.setenv("TEMA", "fedcorp-noite")
    get_settings.cache_clear()
    try:
        r = client.get("/tema.css")
        assert "--cor-primaria: #1a2a42;" in r.text
        assert f"/tema.css?v={tema.carregar('fedcorp-noite').versao}" in client.get("/login").text
    finally:
        monkeypatch.delenv("TEMA")
        get_settings.cache_clear()
    assert "--cor-primaria: #104d7f;" in client.get("/tema.css").text


def test_nenhuma_cor_fixa_no_css_nos_templates_e_no_js():
    """Regra do padrão visual: as telas só usam var(--...). Cor nova entra no contrato e nos temas."""
    achados = []
    arquivos = [RAIZ / "static" / "style.css", RAIZ / "static" / "app.js", *(RAIZ / "templates").rglob("*.html")]
    for arq in arquivos:
        for n, linha in enumerate(arq.read_text(encoding="utf-8").splitlines(), 1):
            if COR_FIXA.search(linha):
                achados.append(f"{arq.relative_to(RAIZ)}:{n}: {linha.strip()[:90]}")
    assert not achados, "Cores fixas (use as variáveis do tema):\n" + "\n".join(achados)


def test_pdf_e_email_sem_cor_fixa_no_codigo():
    for arq in ("services/pdf_cotacao.py", "services/email.py"):
        texto = (RAIZ / arq).read_text(encoding="utf-8")
        assert not re.search(r"#[0-9a-fA-F]{6}\b", texto), arq
