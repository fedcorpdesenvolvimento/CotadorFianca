import os
import re
import sys
import tempfile
from pathlib import Path

from cryptography.fernet import Fernet

# Configuração ANTES de importar o app
_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/teste.db"
os.environ["FERNET_KEY"] = Fernet.generate_key().decode()
os.environ["SECRET_KEY"] = "teste"
os.environ["SEGURADORAS_MODO"] = "mock"
os.environ["SEGURADORAS_REAIS"] = ""          # o .env local pode ligar seguradoras reais
os.environ["BIGDATA_ACCESS_TOKEN"] = "token-de-teste"
os.environ["BIGDATA_TOKEN_ID"] = "id-de-teste"
os.environ["HOMOLOGACAO"] = "true"
os.environ["BREVO_API_KEY"] = ""             # e-mail sempre em modo simulação nos testes
os.environ["SMTP_HOST"] = ""
os.environ["MAIL_FROM"] = "Portal de Teste <portal@teste.local>"
os.environ["EMAIL_WORKER_SEGUNDOS"] = "0"    # os testes chamam o worker na mão
os.environ["APP_BASE_URL"] = ""
os.environ["ADMIN_EMAIL"] = "admin@teste.local"
os.environ["ADMIN_PASSWORD"] = "Admin@1234"
os.environ["LIMITE_REQUISICOES_MINUTO"] = "0"   # todos os testes saem do mesmo IP; o limite tem teste próprio
os.environ["IP_CABECALHO_CONFIAVEL"] = ""
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402
from scripts.seed_demo import SENHA, main as seed  # noqa: E402

CSRF_RE = re.compile(r'name="csrf_token" value="([^"]+)"')


def csrf(client: TestClient, url: str = "/login") -> str:
    html = client.get(url).text
    return CSRF_RE.search(html).group(1)


def login(client: TestClient, email: str, senha: str = SENHA) -> None:
    r = client.post("/login", data={"email": email, "senha": senha, "csrf_token": csrf(client), "next": "/"},
                    follow_redirects=False)
    assert r.status_code == 303, r.text


@pytest.fixture(scope="session", autouse=True)
def _app():
    with TestClient(app):  # dispara o lifespan (create_all + admin inicial)
        seed()
        yield


@pytest.fixture(autouse=True)
def _sem_conexao_too_real():
    """Conexão da Too com client_id e client_secret faz a Too deixar de ser simulada (registry.adapter_da_conexao).
    Cada teste que cria uma começa e termina sem ela, para não mandar as cotações dos outros testes à API."""
    yield
    from app.enums import Seguradora
    from app.database import SessionLocal
    from app.models import CredencialSeguradora
    from app.seguradoras.too import adapter as too_adapter
    with SessionLocal() as db:
        db.query(CredencialSeguradora).filter_by(seguradora=Seguradora.TOO).delete()
        db.commit()
    too_adapter._tokens.clear()


@pytest.fixture(autouse=True)
def _sem_bloqueios_de_login():
    """Todos os testes saem do mesmo IP: os contadores e bloqueios do login começam zerados em cada teste."""
    from app.database import SessionLocal
    from app.models import Limite
    with SessionLocal() as db:
        db.query(Limite).delete()
        db.commit()
    yield


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


COTACAO_VALIDA = {
    "nome": "Maria da Silva", "cpf": "529.982.247-25", "telefone": "(11) 98765-4321",
    "email": "maria@example.com", "cep": "01310-100", "logradouro": "Av. Paulista", "numero": "1500",
    "complemento": "ap 12", "bairro": "Bela Vista", "cidade": "São Paulo", "uf": "SP",
    "finalidade": "RESIDENCIAL", "vigencia_meses": "30", "inicio_vigencia": "2027-01-01",
    "indice_reajuste": "IGP-M", "valor_aluguel": "2.500,00", "valor_condominio": "650,00",
    "valor_iptu": "120,00", "valor_agua": "", "valor_energia": "", "valor_gas": "40,00",
    "cob_danos_imovel": "on", "cob_multa_contratual": "on",
}
