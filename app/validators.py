"""Validações e formatações brasileiras."""

from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def so_digitos(valor: str | None) -> str:
    return re.sub(r"\D", "", valor or "")


def cpf_valido(cpf: str) -> bool:
    cpf = so_digitos(cpf)
    if len(cpf) != 11 or cpf == cpf[0] * 11:
        return False
    for i in (9, 10):
        soma = sum(int(cpf[j]) * ((i + 1) - j) for j in range(i))
        dv = (soma * 10) % 11 % 10
        if dv != int(cpf[i]):
            return False
    return True


def cnpj_valido(cnpj: str) -> bool:
    cnpj = so_digitos(cnpj)
    if len(cnpj) != 14 or cnpj == cnpj[0] * 14:
        return False
    pesos1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    pesos2 = [6] + pesos1
    for pesos, pos in ((pesos1, 12), (pesos2, 13)):
        soma = sum(int(cnpj[i]) * pesos[i] for i in range(pos))
        resto = soma % 11
        dv = 0 if resto < 2 else 11 - resto
        if dv != int(cnpj[pos]):
            return False
    return True


def email_valido(email: str) -> bool:
    return bool(EMAIL_RE.match((email or "").strip()))


def telefone_valido(tel: str) -> bool:
    return len(so_digitos(tel)) in (10, 11)


def parse_moeda(valor: str | None) -> Decimal:
    """Aceita '1.234,56', '1234.56', '1234,56', '' -> Decimal."""
    v = (valor or "").strip().replace("R$", "").replace(" ", "")
    if not v:
        return Decimal("0")
    if "," in v:
        v = v.replace(".", "").replace(",", ".")
    try:
        d = Decimal(v)
    except InvalidOperation as exc:
        raise ValueError(f"Valor inválido: {valor}") from exc
    if d < 0:
        raise ValueError("Valor não pode ser negativo")
    return d.quantize(Decimal("0.01"))


def parse_pct(valor) -> Decimal:
    """Percentual de 0 a 100 com duas casas. Aceita '12,5', '12.5', '12,5%' e vazio (= 0)."""
    v = str(valor if valor is not None else "").strip().replace("%", "").replace(" ", "").replace(",", ".")
    if not v:
        return Decimal("0.00")
    try:
        d = Decimal(v)
    except InvalidOperation as exc:
        raise ValueError(f"Percentual inválido: {valor}") from exc
    if not d.is_finite() or d < 0 or d > 100:
        raise ValueError("Percentual deve ficar entre 0 e 100")
    return d.quantize(Decimal("0.01"))


def fmt_pct(valor) -> str:
    return "-" if valor is None else f"{Decimal(valor):.2f}".replace(".", ",") + "%"


def fmt_moeda(valor) -> str:
    if valor is None:
        return "-"
    s = f"{Decimal(valor):,.2f}"
    return "R$ " + s.replace(",", "X").replace(".", ",").replace("X", ".")


def fmt_cpf(cpf: str) -> str:
    c = so_digitos(cpf)
    return f"{c[:3]}.{c[3:6]}.{c[6:9]}-{c[9:]}" if len(c) == 11 else cpf


def fmt_cnpj(cnpj: str) -> str:
    c = so_digitos(cnpj)
    return f"{c[:2]}.{c[2:5]}.{c[5:8]}/{c[8:12]}-{c[12:]}" if len(c) == 14 else cnpj


def cpf_cnpj_valido(documento: str) -> bool:
    """Pretendente pode ser pessoa física (CPF) ou jurídica (CNPJ)."""
    d = so_digitos(documento)
    return cpf_valido(d) if len(d) == 11 else cnpj_valido(d) if len(d) == 14 else False


def fmt_cpf_cnpj(documento: str) -> str:
    return fmt_cnpj(documento) if len(so_digitos(documento)) == 14 else fmt_cpf(documento)


def rotulo_documento(documento: str) -> str:
    return "CNPJ" if len(so_digitos(documento)) == 14 else "CPF"


def fmt_telefone(tel: str) -> str:
    t = so_digitos(tel)
    if len(t) == 11:
        return f"({t[:2]}) {t[2:7]}-{t[7:]}"
    if len(t) == 10:
        return f"({t[:2]}) {t[2:6]}-{t[6:]}"
    return tel or ""
