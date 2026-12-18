"""Escolhe o adapter de cada seguradora: SEGURADORAS_MODO / SEGURADORAS_REAIS e, para as integrações marcadas
com `real_com_credencial`, a conexão da corretora preenchida."""

from __future__ import annotations

from ..config import get_settings
from ..enums import Seguradora
from .base import CredencialConexao, SeguradoraAdapter
from .mock import MockAdapter
from .allianz import AllianzAdapter
from .junto import JuntoAdapter
from .porto import PortoAdapter
from .pottencial import PottencialAdapter
from .tokio import TokioAdapter
from .too import TooAdapter

ADAPTERS_REAIS: dict[Seguradora, type[SeguradoraAdapter]] = {
    Seguradora.PORTO: PortoAdapter,
    Seguradora.TOO: TooAdapter,
    Seguradora.POTTENCIAL: PottencialAdapter,
    Seguradora.TOKIO: TokioAdapter,
    Seguradora.JUNTO: JuntoAdapter,
    Seguradora.ALLIANZ: AllianzAdapter,
}


def faixa_comissao(seguradora: Seguradora):
    """Faixa de comissão (mínimo, máximo em %) que a seguradora aceita, ou None se não houver limite conhecido."""
    adapter = ADAPTERS_REAIS.get(seguradora)
    return adapter.comissao_faixa if adapter else None


def get_adapter(seguradora: Seguradora) -> SeguradoraAdapter:
    cfg = get_settings()
    # SEGURADORAS_REAIS permite testar uma integração real mantendo as demais simuladas.
    if cfg.seguradoras_modo == "real" or seguradora.value in cfg.seguradoras_reais:
        return ADAPTERS_REAIS[seguradora]()
    return MockAdapter(seguradora)


def adapter_da_conexao(adapter: SeguradoraAdapter, seguradora: Seguradora,
                       cred: CredencialConexao | None) -> SeguradoraAdapter:
    """Troca o simulador pela integração real quando a conexão da corretora já tem as credenciais.

    Vale só para as seguradoras com `real_com_credencial` (hoje a Too): assim que o administrador cadastra
    client_id e client_secret em Cadastros > Corretoras > Conexões, as cotações daquela corretora passam a ir à
    seguradora (homologação ou produção, conforme o ambiente da conexão), sem mexer em variáveis do servidor.
    """
    real = ADAPTERS_REAIS.get(seguradora)
    if (isinstance(adapter, MockAdapter) and real is not None and real.real_com_credencial
            and cred is not None and cred.client_id and cred.client_secret):
        return real()
    return adapter
