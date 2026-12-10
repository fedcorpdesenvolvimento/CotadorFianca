"""Política de retenção e exclusão de dados pessoais (LGPD, arts. 15, 16 e 18).

A LGPD não fixa prazos: manda eliminar o dado quando a finalidade termina, salvo obrigação legal
ou regulatória de guarda. Os prazos abaixo são PARÂMETROS (variáveis de ambiente) e precisam ser
validados pelo encarregado (DPO) / jurídico da Fedcorp:

- RETENCAO_COTACOES_DIAS (padrão 1825 = 5 anos): depois disso a cotação é ANONIMIZADA.
- RETENCAO_LOGS_DIAS     (padrão 1825 = 5 anos): depois disso saem os registros de auditoria e de
  consultas externas.

Anonimizar, e não apagar a linha, preserva os números (valores, seguradoras, datas) para
estatística sem manter nada que identifique a pessoa — dado anonimizado deixa de ser dado pessoal
(art. 12). A anonimização também atende ao pedido de eliminação do titular (art. 18, VI), feita
manualmente por um administrador na tela da cotação.
"""

from __future__ import annotations

from datetime import timedelta

from fastapi import Request
from sqlalchemy.orm import Session, object_session

from ..config import get_settings
from ..models import (
    Auditoria, ConsultaExterna, Cotacao, EmailFila, Limite, Notificacao, ResetSenha, Sinistro, Usuario, agora,
)
from . import auditoria

ANONIMO = "[anonimizado]"
DIAS_FILA_EMAIL = 90


def anonimizar_cotacao(db: Session, c: Cotacao, usuario: Usuario | None, motivo: str,
                       request: Request | None = None, commit: bool = True) -> None:
    """Remove da cotação tudo que identifica o pretendente ou o imóvel e apaga os documentos anexos."""
    if c.anonimizada_em:
        return
    c.nome, c.cpf, c.telefone, c.email = ANONIMO, "0" * 11, "", ""
    c.cep, c.logradouro, c.numero, c.complemento, c.bairro = "0" * 8, ANONIMO, "", None, ""
    c.observacoes = None  # texto livre pode conter dado pessoal
    c.contratacao = None  # dados pessoais do proprietário (cascade apaga do banco)
    if c.parametros_seguradoras and "TOO" in c.parametros_seguradoras:
        # Nascimento, renda e profissão do pretendente (ficha de crédito da Too). Dicionário novo: o SQLAlchemy
        # só grava JSON reatribuído.
        c.parametros_seguradoras = {k: v for k, v in c.parametros_seguradoras.items() if k != "TOO"} or None
    for r in c.resultados:
        r.resposta_bruta = None  # traz o documento enviado à seguradora
        r.protocolo = None
    documentos = len(c.documentos)
    c.documentos.clear()  # PDFs e anexos têm dados pessoais (cascade apaga do banco)
    for apolice in c.apolices:  # a descrição do sinistro é texto livre e pode identificar pessoas
        for s in object_session(c).query(Sinistro).filter_by(apolice_id=apolice.id):
            s.descricao = ANONIMO
    for r in c.resultados:  # cotação anonimizada não é mais consultada nas seguradoras
        r.proxima_consulta_em = r.consultar_ate = None
    c.anonimizada_em = agora()
    auditoria.registrar(db, request, usuario, auditoria.ANONIMIZAR, "Cotacao", c.id,
                        f"{motivo}; {documentos} documento(s) apagado(s)", commit=False)
    if commit:
        db.commit()


def aplicar_retencao(db: Session, usuario: Usuario | None = None, request: Request | None = None) -> dict:
    """Aplica os prazos. Chamada na subida, uma vez por dia e pelo botão da tela de auditoria."""
    cfg = get_settings()
    limite_cotacoes = agora() - timedelta(days=cfg.retencao_cotacoes_dias)
    limite_logs = agora() - timedelta(days=cfg.retencao_logs_dias)

    vencidas = (db.query(Cotacao)
                .filter(Cotacao.criado_em < limite_cotacoes, Cotacao.anonimizada_em.is_(None)).all())
    for c in vencidas:
        anonimizar_cotacao(db, c, usuario, f"retenção de {cfg.retencao_cotacoes_dias} dias", request, commit=False)
    logs = db.query(Auditoria).filter(Auditoria.criado_em < limite_logs).delete(synchronize_session=False)
    consultas = db.query(ConsultaExterna).filter(ConsultaExterna.criado_em < limite_logs).delete(synchronize_session=False)
    db.query(Notificacao).filter(Notificacao.criado_em < limite_logs).delete(synchronize_session=False)
    # E-mails: o HTML completo fica na fila, então 90 dias; links de acesso vencidos e contadores antigos saem em 1 dia
    db.query(EmailFila).filter(EmailFila.criado_em < agora() - timedelta(days=DIAS_FILA_EMAIL)).delete(synchronize_session=False)
    db.query(ResetSenha).filter(ResetSenha.expira_em < agora() - timedelta(days=1)).delete(synchronize_session=False)
    db.query(Limite).filter(Limite.janela_fim < agora() - timedelta(days=1)).delete(synchronize_session=False)

    resultado = {"cotacoes_anonimizadas": len(vencidas), "logs_apagados": logs, "consultas_apagadas": consultas}
    if usuario or any(resultado.values()):  # execução automática sem nada a fazer não polui a trilha
        auditoria.registrar(db, request, usuario, auditoria.RETENCAO, "Politica", None,
                            ", ".join(f"{k}={v}" for k, v in resultado.items()), commit=False)
    db.commit()
    return resultado
