"""Importação de cadastros por planilha (.xlsx ou .csv): administradoras e corretores.

A primeira linha é o cabeçalho. Os nomes das colunas não diferenciam maiúsculas, acentos nem
espaços ("Razão Social" = "razao_social"). Quem já existe (mesmo CNPJ/CPF) é atualizado.
Linhas com problema não são gravadas e voltam na lista de erros, com o número da linha.
"""

from __future__ import annotations

import csv
import io
import unicodedata
from decimal import Decimal

from sqlalchemy.orm import Session

from ..enums import UFS
from ..protecao import ArquivoRecusado, campo_aceita_link, conferir, procurar_link
from ..protecao.arquivos import CSV, XLSX
from ..models import Administradora, Corretor, GerenteComercial
from ..validators import cnpj_valido, cpf_cnpj_valido, email_valido, parse_pct, so_digitos

MAX_BYTES = 5 * 1024 * 1024
MAX_LINHAS = 5000

COLUNAS_CORRETOR = ["nome", "documento", "codigo_susep", "email", "telefone", "comissao_pct"]
COLUNAS_ADMINISTRADORA = ["razao_social", "nome_fantasia", "cnpj", "creci", "email", "telefone", "cep", "logradouro",
                          "numero", "complemento", "bairro", "cidade", "uf", "comissao_pct", "gerente"]
EXEMPLO_CORRETOR = ["Corretor Exemplo Ltda", "11.222.333/0001-81", "123456", "contato@exemplo.com.br",
                    "(11) 98765-4321", "5,00"]
EXEMPLO_ADMINISTRADORA = ["Imobiliária Exemplo Ltda", "Imobiliária Exemplo", "11.222.333/0001-81", "12345-J",
                          "contato@exemplo.com.br", "(11) 3333-4444", "01310-100", "Av. Paulista", "1500", "sala 10",
                          "Bela Vista", "São Paulo", "SP", "10,00", "Nome do gerente comercial"]

APELIDOS = {"cpf": "documento", "cnpj_cpf": "documento", "cpf_cnpj": "documento", "razao_social_nome": "nome",
            "susep": "codigo_susep", "comissao": "comissao_pct", "percentual_comissao": "comissao_pct",
            "%_comissao": "comissao_pct", "gerente_comercial": "gerente", "fantasia": "nome_fantasia",
            "endereco": "logradouro", "estado": "uf", "fone": "telefone", "e-mail": "email"}


class PlanilhaInvalida(ValueError):
    pass


def _chave(texto) -> str:
    t = unicodedata.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode().strip().lower()
    t = "_".join(t.replace("/", " ").split())
    return APELIDOS.get(t, t)


def ler_planilha(nome_arquivo: str, conteudo: bytes) -> list[dict]:
    """Lista de linhas como dicionário {coluna: texto}, cada uma com `_linha` (número na planilha)."""
    try:  # tipo real pelo conteúdo, sem executável nem macro (app/protecao/arquivos.py)
        conferir(nome_arquivo, conteudo, {XLSX, CSV}, MAX_BYTES)
    except ArquivoRecusado as exc:
        raise PlanilhaInvalida(str(exc)) from exc
    if nome_arquivo.lower().endswith(".xlsx"):
        from openpyxl import load_workbook
        try:
            aba = load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True).worksheets[0]
        except Exception as exc:  # noqa: BLE001 — arquivo corrompido ou não é xlsx
            raise PlanilhaInvalida("Não foi possível abrir a planilha .xlsx.") from exc
        bruto = [[("" if c is None else str(c)).strip() for c in linha] for linha in aba.iter_rows(values_only=True)]
    elif nome_arquivo.lower().endswith(".csv"):
        try:
            texto = conteudo.decode("utf-8-sig")
        except UnicodeDecodeError:
            texto = conteudo.decode("latin-1")
        separador = ";" if texto.split("\n", 1)[0].count(";") >= texto.split("\n", 1)[0].count(",") else ","
        bruto = [[c.strip() for c in linha] for linha in csv.reader(io.StringIO(texto), delimiter=separador)]
    else:
        raise PlanilhaInvalida("Envie um arquivo .xlsx ou .csv.")
    bruto = [(i + 1, linha) for i, linha in enumerate(bruto) if any(linha)]
    if len(bruto) < 2:
        raise PlanilhaInvalida("A planilha precisa do cabeçalho e de ao menos uma linha de dados.")
    if len(bruto) - 1 > MAX_LINHAS:
        raise PlanilhaInvalida(f"A planilha tem mais de {MAX_LINHAS} linhas.")
    cabecalho = [_chave(c) for c in bruto[0][1]]
    linhas = [{**{cabecalho[j]: v for j, v in enumerate(linha) if j < len(cabecalho) and cabecalho[j]}, "_linha": n}
              for n, linha in bruto[1:]]
    for linha in linhas:  # mesma regra dos formulários: nenhum campo aceita link
        for coluna, valor in linha.items():
            if coluna != "_linha" and not campo_aceita_link(coluna) and procurar_link(valor):
                raise PlanilhaInvalida(f"Linha {linha['_linha']}, coluna \"{coluna}\": não é permitido incluir links ou "
                                       "endereços de sites.")
    return linhas


def modelo_xlsx(colunas: list[str], exemplo: list[str]) -> bytes:
    from openpyxl import Workbook
    wb = Workbook()
    wb.active.append(colunas)
    wb.active.append(exemplo)
    saida = io.BytesIO()
    wb.save(saida)
    return saida.getvalue()


def _exigir_colunas(linhas: list[dict], obrigatorias: list[str]) -> None:
    faltando = [c for c in obrigatorias if c not in linhas[0]]
    if faltando:
        raise PlanilhaInvalida("Coluna(s) obrigatória(s) ausente(s) no cabeçalho: " + ", ".join(faltando) + ".")


def _comuns(linha: dict, erros: list[str]) -> tuple[Decimal | None, str | None, str | None]:
    """(comissão, e-mail, telefone) já validados; None quando a coluna veio vazia."""
    comissao = None
    if linha.get("comissao_pct"):
        try:
            comissao = parse_pct(linha["comissao_pct"])
        except ValueError:
            erros.append("comissão inválida (use um número de 0 a 100)")
    email = linha.get("email") or None
    if email and not email_valido(email):
        erros.append("e-mail inválido")
    return comissao, email, so_digitos(linha.get("telefone")) or None


def importar_corretores(db: Session, linhas: list[dict]) -> dict:
    _exigir_colunas(linhas, ["nome", "documento"])
    r = {"criados": 0, "atualizados": 0, "erros": []}
    for linha in linhas:
        erros = []
        doc = so_digitos(linha.get("documento"))
        if len(linha.get("nome", "")) < 3:
            erros.append("nome ausente")
        if not cpf_cnpj_valido(doc):
            erros.append("CPF/CNPJ inválido")
        comissao, email, telefone = _comuns(linha, erros)
        if erros:
            r["erros"].append((linha["_linha"], "; ".join(erros)))
            continue
        item = db.query(Corretor).filter_by(documento=doc).first()
        r["atualizados" if item else "criados"] += 1
        item = item or Corretor(documento=doc)
        item.nome = linha["nome"][:200]
        item.codigo_susep = linha.get("codigo_susep") or item.codigo_susep
        item.email, item.telefone = email or item.email, telefone or item.telefone
        if comissao is not None:
            item.comissao_pct = comissao
        db.add(item)
        db.flush()
    db.commit()
    return r


def importar_administradoras(db: Session, linhas: list[dict]) -> dict:
    _exigir_colunas(linhas, ["razao_social", "cnpj"])
    gerentes = {_chave(g.nome): g for g in db.query(GerenteComercial).all()}
    gerentes.update({_chave(g.email): g for g in db.query(GerenteComercial).all() if g.email})
    r = {"criados": 0, "atualizados": 0, "erros": []}
    for linha in linhas:
        erros = []
        cnpj = so_digitos(linha.get("cnpj"))
        if len(linha.get("razao_social", "")) < 3:
            erros.append("razão social ausente")
        if not cnpj_valido(cnpj):
            erros.append("CNPJ inválido")
        uf = (linha.get("uf") or "").upper() or None
        if uf and uf not in UFS:
            erros.append("UF inválida")
        gerente = None
        if linha.get("gerente"):
            gerente = gerentes.get(_chave(linha["gerente"]))
            if gerente is None:
                erros.append(f"gerente comercial não cadastrado: {linha['gerente'][:60]}")
        comissao, email, telefone = _comuns(linha, erros)
        if erros:
            r["erros"].append((linha["_linha"], "; ".join(erros)))
            continue
        item = db.query(Administradora).filter_by(cnpj=cnpj).first()
        r["atualizados" if item else "criados"] += 1
        item = item or Administradora(cnpj=cnpj)
        item.razao_social = linha["razao_social"][:200]
        for campo, tamanho in (("nome_fantasia", 200), ("creci", 30), ("logradouro", 200), ("numero", 20),
                               ("complemento", 100), ("bairro", 100), ("cidade", 100)):
            if linha.get(campo):
                setattr(item, campo, linha[campo][:tamanho])
        item.email, item.telefone = email or item.email, telefone or item.telefone
        item.cep = so_digitos(linha.get("cep"))[:8] or item.cep
        item.uf = uf or item.uf
        if comissao is not None:
            item.comissao_pct = comissao
        if gerente is not None:
            item.gerente_id = gerente.id
        db.add(item)
        db.flush()
    db.commit()
    return r
