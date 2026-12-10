"""Dados do pretendente que a Too exige na ficha de crédito e que o formulário geral da cotação não tem.

Ficam no fim da tela "Nova cotação" (bloco "Dados exigidos pela Too", só com a Too marcada) e no "Alterar e
cotar" da Too. São gravados em `Cotacao.parametros_seguradoras["TOO"]` e, como são dados pessoais (data de
nascimento, renda, profissão), saem da cotação na anonimização (`services/retencao.py`).

Na tela são opcionais: a cotação simulada não precisa deles. Na integração real, sem eles a Too não analisa o
crédito, e o card da Too mostra o que falta (dá para completar em "Alterar e cotar").
"""

from __future__ import annotations

from datetime import date

from ...validators import cnpj_valido, parse_moeda, so_digitos

PREFIXO = "too_"
CAMPOS = ("data_nascimento", "renda_mensal", "vinculo", "profissao")
PROFISSAO_MAX = 40  # limite da Too

# Enum vinculoEmpregaticio da API V2 e o rótulo na tela
VINCULOS = (
    ("Clt", "CLT"),
    ("Autonomo", "Autônomo"),
    ("Empresario", "Empresário"),
    ("FuncionarioPublico", "Funcionário público"),
    ("Aposentado", "Aposentado"),
    ("RendaProvenienteAluguel", "Renda de aluguel"),
    ("Estudante", "Estudante"),
)


def ler(form: dict) -> tuple[dict, dict]:
    """Lê os campos `too_*`. Devolve (parâmetros, erros), erros indexados pelo nome do campo."""
    p, e = {}, {}

    nascimento = str(form.get(PREFIXO + "data_nascimento") or "").strip()
    if nascimento:
        try:
            d = date.fromisoformat(nascimento)
            idade = (date.today() - d).days // 365
            if not 18 <= idade <= 110:
                raise ValueError
            p["data_nascimento"] = d.isoformat()
        except ValueError:
            e[PREFIXO + "data_nascimento"] = "Data de nascimento inválida (o pretendente deve ter 18 anos ou mais)."

    renda = str(form.get(PREFIXO + "renda_mensal") or "").strip()
    if renda:
        try:
            valor = parse_moeda(renda)
            if valor <= 0:
                raise ValueError
            p["renda_mensal"] = str(valor)  # texto: a coluna é JSON
        except (ValueError, ArithmeticError):
            e[PREFIXO + "renda_mensal"] = "Informe a renda mensal em reais."

    vinculo = str(form.get(PREFIXO + "vinculo") or "")
    if vinculo:
        if vinculo in dict(VINCULOS):
            p["vinculo"] = vinculo
        else:
            e[PREFIXO + "vinculo"] = "Selecione o vínculo."

    profissao = " ".join(str(form.get(PREFIXO + "profissao") or "").split())
    if profissao:
        if len(profissao) <= PROFISSAO_MAX:
            p["profissao"] = profissao
        else:
            e[PREFIXO + "profissao"] = f"Profissão: até {PROFISSAO_MAX} caracteres."
    return p, e


def faltando(params: dict) -> list[str]:
    """Rótulos dos dados que faltam para a ficha de crédito da Too."""
    rotulos = {"data_nascimento": "data de nascimento", "renda_mensal": "renda mensal",
               "vinculo": "vínculo empregatício", "profissao": "profissão"}
    return [rotulos[c] for c in CAMPOS if not params.get(c)]


# ---------------- campos da conexão da corretora (Cadastros > Corretoras, só ADMIN) ----------------

PREFIXO_CONEXAO = "too_cx_"
# Opções da conexão que resolvem as divergências da documentação da Too (seção 11 do guia).
# chave nos Extras, rótulo, opções (valor, rótulo); a primeira opção é o padrão do guia V2.
OPCOES_CONEXAO = (
    ("rota_status", "Rota da situação da proposta",
     (("v3", "/fianca/proposta/v3/... (página V2)"), ("sem_v3", "/fianca/proposta/... (collection)"))),
    ("pdf_cotacao", "PDF da cotação", (("post", "POST com corpo (página V2)"), ("get", "GET sem corpo (collection)"))),
    ("comissao_formato", "Comissão enviada como", (("fracao", "fração: 15% = 0.15"), ("percentual", "percentual: 15"))),
    ("data_formato", "Datas enviadas como", (("iso", "aaaa-mm-dd"), ("barra", "aaaa/mm/dd"))),
    ("encargos_zerados", "Encargos sem valor", (("enviar", "enviar 0"), ("omitir", "omitir o campo"))),
)
ESPERA_MAX = 60


def ler_conexao(form: dict, atuais: dict) -> tuple[dict, str | None]:
    """Aplica os campos da Too do formulário de conexão sobre os Extras atuais. Devolve (extras, erro).
    Campo em branco mantém o que já estava; "padrão" volta ao comportamento do guia V2."""
    extras = dict(atuais)
    if form.get(PREFIXO_CONEXAO + "sem_tenant"):
        extras.pop("x_tenant", None)
    else:
        tenant = so_digitos(form.get(PREFIXO_CONEXAO + "x_tenant"))
        if tenant:
            if not cnpj_valido(tenant):
                return atuais, "X-Tenant da Too: informe o CNPJ da corretora (Assessor Digital)."
            extras["x_tenant"] = tenant
    for chave, _, opcoes in OPCOES_CONEXAO:
        valor = str(form.get(PREFIXO_CONEXAO + chave) or "")
        if not valor:
            continue
        if valor not in dict(opcoes):
            return atuais, "Opção inválida na conexão da Too."
        if valor == opcoes[0][0]:
            extras.pop(chave, None)  # padrão do guia: não precisa ficar gravado
        else:
            extras[chave] = valor
    espera = str(form.get(PREFIXO_CONEXAO + "espera") or "").strip()
    if espera:
        if not espera.isdigit() or int(espera) > ESPERA_MAX:
            return atuais, f"Espera pela análise da Too: de 0 a {ESPERA_MAX} segundos."
        extras["espera_analise_segundos"] = int(espera)
    return extras, None


def resumo_conexao(extras: dict) -> str:
    """Texto curto, sem segredo, com as opções da Too gravadas na conexão."""
    partes = []
    if extras.get("x_tenant"):
        partes.append("X-Tenant informado")
    for chave, rotulo, opcoes in OPCOES_CONEXAO:
        if extras.get(chave):
            partes.append(f"{rotulo}: {dict(opcoes).get(extras[chave], extras[chave])}")
    if "espera_analise_segundos" in extras:
        partes.append(f"espera da análise: {extras['espera_analise_segundos']} s")
    return "; ".join(partes) or "padrão do guia V2"
