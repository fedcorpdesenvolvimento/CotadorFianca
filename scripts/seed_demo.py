"""Cria dados de demonstração (corretora, administradora e um usuário de cada perfil).

Uso:  python -m scripts.seed_demo
Senha de todos os usuários demo: Demo@1234   (NÃO usar em produção)
"""

from app.database import Base, SessionLocal, engine
from app.enums import Perfil
from app.models import Administradora, Corretora, Usuario
from app.security import hash_senha
from app.services.conexoes import garantir_seguradoras

SENHA = "Demo@1234"


def main() -> None:
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        garantir_seguradoras(db)
        cor = db.query(Corretora).filter_by(cnpj="11222333000181").first() or Corretora(
            razao_social="Corretora Demo Ltda", nome_fantasia="Corretora Demo", cnpj="11222333000181",
            codigo_susep="202012345", email="contato@corretorademo.com.br", telefone="11999990000")
        db.add(cor)
        db.flush()
        adm = db.query(Administradora).filter_by(cnpj="98765432000198").first() or Administradora(
            razao_social="Imobiliária Exemplo S.A.", nome_fantasia="Imobiliária Exemplo", cnpj="98765432000198",
            creci="J-12345", email="locacao@exemplo.com.br", telefone="1133334444", cep="01310100",
            logradouro="Avenida Paulista", numero="1000", bairro="Bela Vista", cidade="São Paulo", uf="SP")
        adm.corretora_padrao_id = cor.id
        db.add(adm)
        db.flush()
        for nome, email, perfil, adm_id in [
            ("Admin Demo", "admin@demo.local", Perfil.ADMIN, None),
            ("Operador Fedcorp", "fedcorp@demo.local", Perfil.FEDCORP, None),
            ("Cliente Imobiliária", "cliente@demo.local", Perfil.CLIENTE, adm.id),
            ("Financeiro Demo", "financeiro@demo.local", Perfil.FINANCEIRO, None),
        ]:
            if not db.query(Usuario).filter_by(email=email).first():
                db.add(Usuario(nome=nome, email=email, senha_hash=hash_senha(SENHA), perfil=perfil,
                               administradora_id=adm_id))
        db.commit()
    print("Dados demo criados. Usuários: admin@demo.local, fedcorp@demo.local, cliente@demo.local, "
          f"financeiro@demo.local / {SENHA}")


if __name__ == "__main__":
    main()
