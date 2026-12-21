"""Orquestra o envio de uma cotação a várias seguradoras em paralelo e a consulta periódica das pendentes."""

from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy.orm import Session

from ..config import get_settings
from ..enums import Ambiente, Seguradora, StatusCotacao, StatusResultado
from ..models import Cotacao, CotacaoResultado, CredencialSeguradora, Notificacao, SeguradoraComercial, agora
from ..seguradoras import CredencialConexao, PedidoCotacao, RespostaCotacao, get_adapter
from ..seguradoras.registry import adapter_da_conexao, faixa_comissao
from . import ajustes_seguradora, contexto
from .conexoes import ambiente_ativo, montar_conexao

logger = logging.getLogger(__name__)

TIMEOUT_POR_SEGURADORA = 100  # segundos; a Pottencial leva de 40 a 52 s na homologação


def montar_pedido(c: Cotacao) -> PedidoCotacao:
    return PedidoCotacao(
        cotacao_id=c.id, nome=c.nome, cpf=c.cpf, telefone=c.telefone, email=c.email,
        finalidade=c.finalidade.value, cep=c.cep, logradouro=c.logradouro, numero=c.numero,
        complemento=c.complemento, bairro=c.bairro, cidade=c.cidade, uf=c.uf,
        vigencia_meses=c.vigencia_meses, inicio_vigencia=c.inicio_vigencia,
        indice_reajuste=c.indice_reajuste.value,
        valor_aluguel=c.valor_aluguel, valor_condominio=c.valor_condominio, valor_iptu=c.valor_iptu,
        valor_agua=c.valor_agua, valor_energia=c.valor_energia, valor_gas=c.valor_gas,
        cob_danos_imovel=c.cob_danos_imovel, cob_multa_contratual=c.cob_multa_contratual,
        cob_pintura_interna=c.cob_pintura_interna,
        corretora_cnpj=c.corretora.cnpj, administradora_cnpj=c.administradora.cnpj,
        corretora_razao_social=c.corretora.razao_social or "",
        multiplo_garantia=c.multiplo_garantia or 30, imovel_habitado=bool(c.imovel_habitado),
        desconto_pct=c.desconto_pct or Decimal(0), agravo_pct=c.agravo_pct or Decimal(0),
        parametros_seguradoras=dict(c.parametros_seguradoras or {}),
    )


def pedido_da_seguradora(pedido: PedidoCotacao, comercial: SeguradoraComercial | None,
                         seguradora: Seguradora | None = None) -> PedidoCotacao:
    """Pedido de UMA seguradora: os ajustes feitos só para ela na tela do resultado (múltiplo, desconto,
    coberturas...) e as condições comerciais cadastradas: a comissão da corretora e, se não houver desconto
    nem agravo pedido, o desconto padrão daquela seguradora."""
    ajustada = False
    if seguradora is not None:
        pedido = ajustes_seguradora.aplicar(pedido, seguradora)
        # Comissão informada para esta seguradora (nova cotação ou "Alterar e cotar") vale sobre a cadastrada.
        ajustada = ajustes_seguradora.comissao_ajustada(pedido, seguradora)
    if comercial is not None:
        desconto = pedido.desconto_pct
        if not desconto and not pedido.agravo_pct:
            desconto = comercial.desconto_pct or Decimal(0)
        pedido = replace(pedido, desconto_pct=desconto)
        if not ajustada:
            pedido = replace(pedido, comissao_pct=comercial.comissao_pct or Decimal(0))
    return _comissao_minima(pedido, seguradora)


def _comissao_minima(pedido: PedidoCotacao, seguradora: Seguradora | None) -> PedidoCotacao:
    """Comissão zerada numa seguradora que exige um mínimo (ex.: Too, 10%): vale o mínimo da faixa dela.
    Quem vê a comissão é avisado na tela antes de enviar; os demais perfis nem a enxergam."""
    faixa = faixa_comissao(seguradora) if seguradora is not None else None
    if faixa and not (pedido.comissao_pct or Decimal(0)):
        return replace(pedido, comissao_pct=faixa[0])
    return pedido


def _comerciais(db: Session, seguradoras) -> dict[Seguradora, SeguradoraComercial]:
    lista = list(seguradoras)
    if not lista:
        return {}
    return {c.seguradora: c for c in db.query(SeguradoraComercial).filter(SeguradoraComercial.seguradora.in_(lista))}


def carregar_credencial(db: Session, corretora_id: int, seguradora: Seguradora,
                        ambiente: Ambiente | None = None) -> CredencialConexao | None:
    q = db.query(CredencialSeguradora).filter_by(corretora_id=corretora_id, seguradora=seguradora, ativa=True)
    if ambiente:
        q = q.filter_by(ambiente=ambiente)
    # Ambiente desativado no cadastro da seguradora não é usado.
    creds = [c for c in q.all() if ambiente_ativo(db, seguradora, c.ambiente)]
    # Preferência: produção > homologação
    creds.sort(key=lambda c: c.ambiente != Ambiente.PRODUCAO)
    if not creds:
        return None
    return montar_conexao(db, creds[0])


def _executar(seguradora: Seguradora, pedido: PedidoCotacao, cred: CredencialConexao | None,
              protocolo: str | None = None) -> RespostaCotacao:
    """Primeira chamada: cotar. Com `protocolo` (consulta periódica): consultar a cotação que já existe."""
    try:
        adapter = adapter_da_conexao(get_adapter(seguradora), seguradora, cred)
        return adapter.consultar(pedido, cred, protocolo) if protocolo else adapter.cotar(pedido, cred)
    except Exception as exc:  # falha técnica vira ERRO, não derruba as outras seguradoras
        # Só o tipo do erro: a mensagem e o traceback podem conter dados do pedido (LGPD).
        logger.error("Erro na cotação %s / %s (%s)", pedido.cotacao_id, seguradora.value, type(exc).__name__)
        return RespostaCotacao(seguradora, StatusResultado.ERRO, mensagem=str(exc)[:500])


def _aplicar(resultado: CotacaoResultado, r: RespostaCotacao) -> None:
    """Copia a resposta da seguradora para o registro e agenda (ou encerra) a consulta periódica."""
    resultado.status, resultado.protocolo = r.status, r.protocolo
    resultado.premio_mensal, resultado.premio_total = r.premio_mensal, r.premio_total
    resultado.parcelas_max, resultado.lmi_total = r.parcelas_max, r.lmi_total
    resultado.coberturas = [c.to_dict() for c in r.coberturas]
    resultado.validade_dias, resultado.mensagem = r.validade_dias, r.mensagem
    resultado.simulado, resultado.resposta_bruta = r.simulado, r.resposta_bruta
    if r.reconsultar:
        cfg = get_settings()
        resultado.consultar_ate = resultado.consultar_ate or agora() + timedelta(days=cfg.consulta_periodica_dias)
        resultado.proxima_consulta_em = agora() + timedelta(minutes=cfg.consulta_periodica_minutos)
    else:
        resultado.proxima_consulta_em = resultado.consultar_ate = None


def _atualizar_status(cotacao: Cotacao) -> None:
    erros = sum(1 for r in cotacao.resultados if r.status == StatusResultado.ERRO)
    if erros and erros == len(cotacao.resultados):
        cotacao.status = StatusCotacao.ERRO
    elif erros:
        cotacao.status = StatusCotacao.PARCIAL
    else:
        cotacao.status = StatusCotacao.CONCLUIDA


def processar_cotacao(db: Session, cotacao: Cotacao, seguradoras: list[Seguradora]) -> Cotacao:
    pedido = montar_pedido(cotacao)
    creds = {s: carregar_credencial(db, cotacao.corretora_id, s) for s in seguradoras}
    comerciais = _comerciais(db, seguradoras)

    with ThreadPoolExecutor(max_workers=len(seguradoras) or 1) as pool:
        futuros = {s: contexto.submeter(pool, _executar, s, pedido_da_seguradora(pedido, comerciais.get(s), s), creds[s])
                   for s in seguradoras}
        respostas = []
        for s, fut in futuros.items():
            try:
                respostas.append(fut.result(timeout=TIMEOUT_POR_SEGURADORA))
            except Exception as exc:
                respostas.append(RespostaCotacao(s, StatusResultado.ERRO, mensagem=f"Tempo esgotado: {exc}"))

    for r in respostas:
        resultado = CotacaoResultado(seguradora=r.seguradora, status=r.status)
        _aplicar(resultado, r)
        cotacao.resultados.append(resultado)
    _atualizar_status(cotacao)
    db.commit()
    return cotacao


def recotar_seguradora(db: Session, cotacao: Cotacao, resultado: CotacaoResultado) -> CotacaoResultado:
    """Cota de novo só UMA seguradora (ex.: depois de alterar as condições dela). Atualiza o mesmo registro,
    que mantém o id; a consulta periódica recomeça do zero."""
    s = resultado.seguradora
    cred = carregar_credencial(db, cotacao.corretora_id, s)
    pedido = pedido_da_seguradora(montar_pedido(cotacao), _comerciais(db, [s]).get(s), s)
    with ThreadPoolExecutor(max_workers=1) as pool:
        try:
            resposta = contexto.submeter(pool, _executar, s, pedido, cred).result(timeout=TIMEOUT_POR_SEGURADORA)
        except Exception as exc:
            resposta = RespostaCotacao(s, StatusResultado.ERRO, mensagem=f"Tempo esgotado: {exc}")
    resultado.consultar_ate, resultado.consultas, resultado.criado_em = None, 0, agora()
    _aplicar(resultado, resposta)
    _atualizar_status(cotacao)
    db.commit()
    return resultado


def pode_reanalisar(resultado: CotacaoResultado) -> bool:
    """Reanálise pela API: resposta REAL recusada, com o número da cotação, de integração que oferece a operação."""
    from ..seguradoras.registry import ADAPTERS_REAIS
    adapter = ADAPTERS_REAIS.get(resultado.seguradora)
    return bool(adapter and adapter.aceita_reanalise and not resultado.simulado
                and resultado.status == StatusResultado.RECUSADA and resultado.protocolo)


def reanalisar_seguradora(db: Session, cotacao: Cotacao, resultado: CotacaoResultado, justificativa: str,
                          anexos: list[tuple[str, bytes]]) -> CotacaoResultado:
    """Pede à seguradora a reanálise da cotação recusada (mesmo número), com justificativa e anexos já conferidos.
    Atualiza o mesmo registro; se ficar em análise, a consulta periódica acompanha."""
    from ..seguradoras.registry import ADAPTERS_REAIS
    if not pode_reanalisar(resultado):
        raise ValueError("Reanálise indisponível para esta resposta.")
    s = resultado.seguradora
    cred = carregar_credencial(db, cotacao.corretora_id, s)
    pedido = pedido_da_seguradora(montar_pedido(cotacao), _comerciais(db, [s]).get(s), s)
    adapter = ADAPTERS_REAIS[s]()
    with ThreadPoolExecutor(max_workers=1) as pool:
        try:
            resposta = contexto.submeter(pool, adapter.reanalisar, pedido, cred, resultado.protocolo, justificativa,
                                         anexos).result(timeout=TIMEOUT_POR_SEGURADORA)
        except Exception as exc:  # noqa: BLE001 — falha técnica: a recusa anterior continua valendo
            logger.error("Erro na reanálise %s / %s (%s)", cotacao.id, s.value, type(exc).__name__)
            raise RuntimeError(str(exc)[:300] or type(exc).__name__) from None
    resultado.consultar_ate, resultado.consultas = None, 0
    _aplicar(resultado, resposta)
    _atualizar_status(cotacao)
    db.commit()
    return resultado


# ---------------- documento da seguradora (proposta / minuta / PDF da cotação) ----------------

def rotulo_documento_seguradora(resultado: CotacaoResultado) -> str | None:
    """Rótulo do botão de download no card, ou None se não há documento a buscar: só respostas reais (não
    simuladas), aceitas, com protocolo e de uma integração que oferece o documento."""
    from ..seguradoras.registry import ADAPTERS_REAIS
    if resultado.simulado or resultado.status != StatusResultado.ACEITA or not resultado.protocolo:
        return None
    adapter = ADAPTERS_REAIS.get(resultado.seguradora)
    return adapter.documento_rotulo if adapter else None


def baixar_documento_seguradora(db: Session, cotacao: Cotacao, resultado: CotacaoResultado):
    """Pede à seguradora, na hora, o documento da proposta. Devolve `DocumentoSeguradora`; erro vira exceção."""
    from ..seguradoras.registry import ADAPTERS_REAIS
    s = resultado.seguradora
    cred = carregar_credencial(db, cotacao.corretora_id, s)
    pedido = pedido_da_seguradora(montar_pedido(cotacao), _comerciais(db, [s]).get(s), s)
    adapter = ADAPTERS_REAIS[s]()
    with ThreadPoolExecutor(max_workers=1) as pool:  # mesmo limite de tempo das cotações
        return contexto.submeter(pool, adapter.documento_proposta, pedido, cred, resultado.protocolo,
                           resultado.resposta_bruta).result(timeout=TIMEOUT_POR_SEGURADORA)


# ---------------- consulta periódica das cotações pendentes ----------------

def _com_fuso(valor: datetime) -> datetime:
    return valor if valor.tzinfo else valor.replace(tzinfo=timezone.utc)  # SQLite devolve sem fuso


def notificar(db: Session, cotacao: Cotacao, mensagem: str) -> None:
    """Novidade para o sino de quem criou a cotação. O texto não leva dado pessoal."""
    db.add(Notificacao(usuario_id=cotacao.usuario_id, cotacao_id=cotacao.id, mensagem=mensagem[:300]))


def reconsultar_pendentes(db: Session) -> int:
    """Consulta de novo as seguradoras que ficaram de responder depois (ex.: tomador em análise na Junto).

    Chamada a cada poucos minutos pelo sistema; cada resultado respeita o próprio intervalo
    (CONSULTA_PERIODICA_MINUTOS) e desiste após CONSULTA_PERIODICA_DIAS. Devolve quantos foram consultados.
    """
    momento = agora()
    pendentes = (db.query(CotacaoResultado)
                 .filter(CotacaoResultado.proxima_consulta_em.is_not(None),
                         CotacaoResultado.proxima_consulta_em <= momento).all())
    for resultado in pendentes:
        cotacao, rotulo = resultado.cotacao, resultado.seguradora.rotulo
        if cotacao.anonimizada_em:
            resultado.proxima_consulta_em = resultado.consultar_ate = None
        elif resultado.consultar_ate and _com_fuso(resultado.consultar_ate) < momento:
            resultado.proxima_consulta_em = resultado.consultar_ate = None
            resultado.mensagem = (f"Prazo de espera esgotado sem resposta definitiva da {rotulo}. "
                                  f"Última situação: {resultado.mensagem or 'sem detalhe'}")[:500]
            notificar(db, cotacao, f"Cotação {cotacao.codigo}: {rotulo} não respondeu dentro do prazo de espera.")
        else:
            antes = resultado.status
            cred = carregar_credencial(db, cotacao.corretora_id, resultado.seguradora)
            comercial = _comerciais(db, [resultado.seguradora]).get(resultado.seguradora)
            resposta = _executar(resultado.seguradora,
                                 pedido_da_seguradora(montar_pedido(cotacao), comercial, resultado.seguradora),
                                 cred, resultado.protocolo)
            _aplicar(resultado, resposta)
            resultado.consultas = (resultado.consultas or 0) + 1
            if resultado.status != antes or not resposta.reconsultar:
                situacao = resultado.status.value.replace("_", " ").capitalize()
                notificar(db, cotacao, f"Cotação {cotacao.codigo}: {rotulo} respondeu — {situacao}.")
            _atualizar_status(cotacao)
        db.commit()  # um por vez: uma falha adiante não desfaz o que já foi consultado
    return len(pendentes)
