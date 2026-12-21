// Máscaras, busca do nome pelo CPF (BigData), busca de CEP (ViaCEP + BigData) e total mensal. Sem dependências.
(function () {
  const dig = (v) => (v || "").replace(/\D/g, "");
  const mascaras = {
    cpf: (v) => dig(v).slice(0, 11).replace(/(\d{3})(\d)/, "$1.$2").replace(/(\d{3})(\d)/, "$1.$2").replace(/(\d{3})(\d{1,2})$/, "$1-$2"),
    cnpj: (v) => dig(v).slice(0, 14).replace(/^(\d{2})(\d)/, "$1.$2").replace(/^(\d{2})\.(\d{3})(\d)/, "$1.$2.$3").replace(/\.(\d{3})(\d)/, ".$1/$2").replace(/(\d{4})(\d)/, "$1-$2"),
    cpfcnpj: (v) => (dig(v).length > 11 ? mascaras.cnpj(v) : mascaras.cpf(v)),
    cep: (v) => dig(v).slice(0, 8).replace(/(\d{5})(\d)/, "$1-$2"),
    tel: (v) => {
      const d = dig(v).slice(0, 11);
      return d.length > 10 ? d.replace(/(\d{2})(\d{5})(\d{0,4})/, "($1) $2-$3")
                           : d.replace(/(\d{2})(\d{0,4})(\d{0,4})/, "($1) $2-$3").replace(/-$/, "");
    },
    moeda: (v) => {
      const d = dig(v);
      if (!d) return "";
      const n = (parseInt(d, 10) / 100).toFixed(2);
      return n.replace(".", ",").replace(/\B(?=(\d{3})+(?!\d))/g, ".");
    },
  };
  const paraNumero = (v) => parseFloat((v || "0").replace(/\./g, "").replace(",", ".")) || 0;
  const brl = (n) => n.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });

  document.querySelectorAll("[data-mask]").forEach((el) => {
    const fn = mascaras[el.dataset.mask];
    if (!fn) return;
    if (el.value) el.value = el.dataset.mask === "moeda" && /^\d+(\.\d+)?$/.test(el.value)
      ? fn(Number(el.value).toFixed(2)) : fn(el.value);
    el.addEventListener("input", () => { el.value = fn(el.value); atualizarTotal(); });
  });

  function atualizarTotal() {
    const alvo = document.getElementById("total-mensal");
    if (!alvo) return;
    let soma = 0;
    document.querySelectorAll("[data-soma]").forEach((el) => (soma += paraNumero(el.value)));
    alvo.textContent = brl(soma);
  }
  atualizarTotal();

  // CEP: preenche o endereço. Trocou o CEP, troca TUDO o que veio da consulta (logradouro, bairro, cidade e
  // UF) e limpa número e complemento, que eram do endereço anterior.
  document.querySelectorAll("[data-cep]").forEach((el) => {
    const campo = (id) => document.getElementById(id);
    // Tela reaberta com o endereço já preenchido (erro de validação, edição): não consulta de novo sem troca.
    let ultimo = campo("logradouro")?.value || campo("cidade")?.value ? dig(el.value) : "";
    el.addEventListener("blur", async () => {
      const cep = dig(el.value);
      if (cep.length !== 8 || cep === ultimo) return;
      const trocou = ultimo !== "";
      ultimo = cep;
      const set = (id, v) => { const f = campo(id); if (f) f.value = v || ""; };
      ["logradouro", "bairro", "cidade", "uf"].forEach((id) => set(id, ""));
      if (trocou) ["numero", "complemento"].forEach((id) => set(id, ""));
      let d = null;
      try {
        const r = await fetch(`https://viacep.com.br/ws/${cep}/json/`);
        d = await r.json();
      } catch (_) { /* ViaCEP fora do ar: tenta a BigData abaixo */ }
      if (dig(el.value) !== cep) return;  // resposta de um CEP que o usuário já trocou
      if (d && !d.erro) {
        set("logradouro", d.logradouro); set("bairro", d.bairro); set("cidade", d.localidade); set("uf", d.uf);
      }
      if (!d || d.erro || !d.localidade) {
        // A BigData só devolve cidade e UF (não tem logradouro nem bairro); é a reserva do ViaCEP.
        const b = await consultar("cep", { cep });  // null se a administradora não liberou
        if (b && dig(el.value) === cep) { set("cidade", b.cidade); set("uf", b.uf); }
      }
      if (dig(el.value) !== cep) return;  // o usuário já mudou o CEP de novo
      if (campo("cidade")?.value) campo("numero")?.focus();
    });
  });

  // POST ao próprio portal (com CSRF); devolve o JSON ou null em qualquer falha.
  // Só chama se a administradora da cotação tiver a consulta automática liberada (o servidor confere de novo).
  async function consultar(tipo, campos) {
    const csrf = document.querySelector('input[name="csrf_token"]')?.value;
    const liberadas = document.getElementById("form-cotacao")?.dataset.consultaAdm || "";
    const adm = document.getElementById("administradora_id")?.value || "";
    if (!csrf || !(liberadas === "todas" || (adm && liberadas.split(",").includes(adm)))) return null;
    const corpo = new URLSearchParams({ csrf_token: csrf, administradora_id: adm, ...campos });
    try {
      const r = await fetch(`/api/consultas/${tipo}`, { method: "POST", body: corpo, headers: { Accept: "application/json" } });
      return r.ok ? await r.json() : null;
    } catch (_) { return null; }
  }

  // CPF ou CNPJ do pretendente: busca o nome / razão social e a situação na Receita (BigData).
  // Trocou o documento, troca o que veio da consulta: o nome e a situação passam a ser os do documento novo.
  document.querySelectorAll("[data-doc]").forEach((el) => {
    const info = document.getElementById("doc-info");
    const nome = document.getElementById("nome");
    // Tela reaberta com o nome já preenchido (erro de validação): não consulta de novo sem troca do documento.
    let ultimo = nome?.value ? dig(el.value) : "";
    let nomeDaConsulta = "";  // último nome preenchido pela consulta
    // Data de nascimento (bloco da Too): também vem da consulta do CPF.
    const nasc = document.getElementById("too_data_nascimento");
    let nascDaConsulta = "";
    el.addEventListener("blur", async () => {
      const doc = dig(el.value);
      if ((doc.length !== 11 && doc.length !== 14) || doc === ultimo) return;
      ultimo = doc;
      const rotulo = doc.length === 14 ? "CNPJ" : "CPF";
      if (info) info.textContent = "";
      // O nome que veio do documento anterior não vale para o novo (o digitado à mão fica até a resposta).
      if (nome && nomeDaConsulta && nome.value === nomeDaConsulta) nome.value = "";
      nomeDaConsulta = "";
      if (nasc && nascDaConsulta && nasc.value === nascDaConsulta) nasc.value = "";
      nascDaConsulta = "";
      const p = await consultar("documento", { documento: doc });
      if (dig(el.value) !== doc) return;  // o usuário já mudou o documento
      if (!p) return;  // consulta não liberada, não encontrado ou falha: preenchimento manual
      if (nome && p.nome) { nome.value = p.nome; nomeDaConsulta = p.nome; }
      if (nasc && p.nascimento) { nasc.value = p.nascimento; nascDaConsulta = p.nascimento; }
      if (info) info.textContent = p.situacao ? `Situação do ${rotulo} na Receita: ${p.situacao}` : "";
    });
  });

  // Datas: o ano tem no máximo 4 dígitos (sem o limite, o navegador aceita anos de 5 e 6 dígitos).
  document.querySelectorAll('input[type="date"]').forEach((el) => {
    if (!el.max) el.max = "9999-12-31";
  });

  // Telas com dados pessoais (cotações): dificulta cópia e impressão e marca a tela com o usuário.
  // Não impede captura de tela pelo sistema operacional nem foto; serve para inibir e rastrear.
  if (document.body.classList.contains("protegido")) {
    ["copy", "cut", "contextmenu", "dragstart"].forEach((ev) =>
      document.addEventListener(ev, (e) => e.preventDefault()));
    document.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "p") e.preventDefault();  // imprimir
    });
    document.addEventListener("keyup", (e) => {
      // PrintScreen não pode ser bloqueado; tenta ao menos limpar a área de transferência.
      if (e.key === "PrintScreen") navigator.clipboard?.writeText("").catch(() => {});
    });
  }
  // Marca d'água com o usuário: só quando ligada no servidor (MARCA_DAGUA=true), que então manda data-marca.
  if (document.body.classList.contains("protegido") && document.body.dataset.marca) {
    const texto = `${document.body.dataset.marca} · ${new Date().toLocaleString("pt-BR")}`
      .replace(/[<>&"']/g, "");
    // Cor do texto do tema (/tema.css); o SVG da imagem de fundo não enxerga as variáveis CSS.
    const cor = (getComputedStyle(document.documentElement).getPropertyValue("--cor-texto").trim() || "black")
      .replace(/[^#a-zA-Z0-9(),.\s%]/g, "");
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="420" height="220"><text x="10" y="120" ` +
      `transform="rotate(-24 210 110)" font-family="sans-serif" font-size="15" fill="${cor}">${texto}</text></svg>`;
    const marca = document.createElement("div");
    marca.className = "marca-dagua";
    marca.style.backgroundImage = `url("data:image/svg+xml,${encodeURIComponent(svg)}")`;
    document.body.appendChild(marca);
  }

  // Seguradoras que só atendem pessoa jurídica: desabilitadas enquanto o documento for um CPF.
  // (Campo desabilitado não é enviado; o servidor aplica a mesma regra de qualquer forma.)
  const docCotacao = document.querySelector("[data-doc]");
  const soPj = document.querySelectorAll("[data-somente-pj]");
  if (docCotacao && soPj.length) {
    const ajustar = () => {
      const pf = dig(docCotacao.value).length === 11;
      soPj.forEach((c) => { c.disabled = pf; c.closest("label")?.classList.toggle("desabilitado", pf); });
    };
    docCotacao.addEventListener("input", ajustar);
    ajustar();
  }

  // Sino: confere a cada minuto se há novidade nas cotações do usuário.
  const sinoN = document.getElementById("sino-n");
  if (sinoN) {
    let anterior = parseInt(sinoN.textContent, 10) || 0;
    setInterval(async () => {
      if (document.hidden) return;
      try {
        const r = await fetch("/api/notificacoes/contagem", { headers: { Accept: "application/json" } });
        if (!r.ok || !(r.headers.get("content-type") || "").includes("json")) return;  // sessão expirada etc.
        const n = (await r.json()).nao_lidas || 0;
        sinoN.textContent = n;
        sinoN.hidden = n === 0;
        if (n > anterior) {
          const sino = document.getElementById("sino");
          sino.classList.remove("novo"); void sino.offsetWidth; sino.classList.add("novo");
        }
        anterior = n;
      } catch (_) { /* sem rede: tenta de novo no próximo minuto */ }
    }, 60000);
  }

  // Ao escolher um corretor, sugere a comissão padrão dele no campo ao lado.
  document.querySelectorAll("select[data-comissao-de]").forEach((sel) => {
    sel.addEventListener("change", () => {
      const pct = sel.selectedOptions[0]?.dataset.pct;
      const campo = sel.closest("form")?.querySelector('input[name="comissao_pct"]');
      if (campo && pct !== undefined) campo.value = String(pct).replace(".", ",");
    });
  });

  // Painel da tela inicial: filtro por texto e pelos cartões de situação (combinados).
  const linhasPainel = document.querySelectorAll("#painel-linhas tr");
  if (linhasPainel.length) {
    const campo = document.getElementById("painel-filtro");
    const cartoes = document.querySelectorAll(".painel-cartao");
    const semAcento = (t) => t.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
    let situacao = "";
    const aplicar = () => {
      const texto = semAcento(campo.value.trim());
      let visiveis = 0;
      linhasPainel.forEach((tr) => {
        const mostra = (!situacao || tr.dataset.situacao === situacao) && (!texto || semAcento(tr.textContent).includes(texto));
        tr.hidden = !mostra;
        if (mostra) visiveis += 1;
      });
      document.getElementById("painel-total").textContent = visiveis;
      document.getElementById("painel-vazio").hidden = visiveis > 0;
    };
    campo.addEventListener("input", aplicar);
    cartoes.forEach((b) => b.addEventListener("click", () => {
      situacao = situacao === b.dataset.situacao ? "" : b.dataset.situacao;
      cartoes.forEach((x) => x.setAttribute("aria-pressed", String(x.dataset.situacao === situacao)));
      aplicar();
    }));
  }

  // Janela do painel: links com data-janela trazem só o miolo da página e mostram por cima da lista.
  const janela = document.getElementById("janela");
  if (janela && typeof janela.showModal === "function") {
    const corpo = document.getElementById("janela-corpo");
    document.querySelectorAll("a[data-janela]").forEach((a) => a.addEventListener("click", async (e) => {
      e.preventDefault();
      document.querySelectorAll(".painel-opcoes[open]").forEach((d) => d.removeAttribute("open"));
      document.getElementById("janela-titulo").textContent = a.dataset.janela;
      corpo.textContent = "Carregando...";
      janela.showModal();
      try {
        const r = await fetch(a.href, { headers: { "X-Requested-With": "fetch" }, credentials: "same-origin" });
        if (!r.ok || r.redirected) throw new Error("falha");
        corpo.innerHTML = await r.text();  // HTML gerado pelo próprio portal, já com escape
      } catch (erro) {
        window.location.href = a.href;  // sessão vencida ou falha de rede: abre a página normal
      }
    }));
    document.getElementById("janela-fechar").addEventListener("click", () => janela.close());
    janela.addEventListener("click", (e) => { if (e.target === janela) janela.close(); });
    document.addEventListener("click", (e) => {
      document.querySelectorAll(".painel-opcoes[open]").forEach((d) => { if (!d.contains(e.target)) d.removeAttribute("open"); });
    });
  }

  // Olho do campo de senha: alterna entre mostrar e ocultar o que está sendo digitado.
  document.querySelectorAll("[data-ver-senha]").forEach((botao) => {
    const campo = document.getElementById(botao.dataset.verSenha);
    if (!campo) return;
    botao.addEventListener("click", () => {
      const mostrar = campo.type === "password";
      campo.type = mostrar ? "text" : "password";
      botao.setAttribute("aria-pressed", String(mostrar));
      const rotulo = mostrar ? "Ocultar senha" : "Mostrar senha";
      botao.setAttribute("aria-label", rotulo);
      botao.title = rotulo;
      campo.focus();
    });
  });

  // Campos próprios de uma seguradora (Pottencial, Too) só aparecem quando ela está entre as consultadas.
  [["sec-pottencial", "POTTENCIAL"], ["sec-too", "TOO"]].forEach(([id, codigo]) => {
    const secao = document.getElementById(id);
    const marca = document.querySelector(`input[name="seguradoras"][value="${codigo}"]`);
    if (secao && marca) {
      const mostrar = () => { secao.hidden = !marca.checked; };
      marca.addEventListener("change", mostrar);
      mostrar();
    }
  });

  // Comissão zerada numa seguradora que exige um mínimo (Too: 10%): preenche o mínimo e pergunta se o usuário
  // mantém. Se não, fica na tela com o cursor no campo. Registrado ANTES da camada "carregando", que só abre
  // se o envio seguir. O servidor aplica o mesmo mínimo para quem não vê o campo.
  document.querySelectorAll("form").forEach((form) => {
    const campos = form.querySelectorAll("input[data-comissao-min]");
    if (!campos.length) return;
    form.addEventListener("submit", (ev) => {
      if (ev.submitter?.name === "acao") return;  // "Voltar às condições da cotação" não usa o campo
      for (const el of campos) {
        if (el.closest("[hidden]")) continue;  // seguradora desmarcada
        const minimo = parseFloat(el.dataset.comissaoMin) || 0;  // atributos vêm com ponto decimal
        const vazio = !el.value.trim();
        if (paraNumero(el.value) > 0 || (vazio && parseFloat(el.dataset.comissaoCadastrada) > 0)) continue;
        const pct = (n) => n.toLocaleString("pt-BR", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
        const seg = el.dataset.comissaoSeguradora || "seguradora";
        el.value = pct(minimo);
        const faixa = el.dataset.comissaoMax ? ` de ${pct(minimo)}% a ${pct(parseFloat(el.dataset.comissaoMax))}%` : "";
        const manter = window.confirm(`A comissão da corretora na ${seg} está zerada, e a ${seg} exige comissão${faixa}.\n\n` +
          `O portal preencheu ${pct(minimo)}% (o mínimo). Deseja manter?\n\n` +
          "OK = manter e enviar.   Cancelar = voltar à tela para alterar a comissão.");
        if (!manter) {
          ev.preventDefault();
          ev.stopImmediatePropagation();
          el.focus();
          el.select();
          return;
        }
      }
    });
  });

  // Formulários que chamam as seguradoras (data-carregando): camada com o símbolo Fedcorp girando enquanto o
  // servidor espera as respostas. A camada cobre a tela, o que também evita o clique duplo.
  document.querySelectorAll("form[data-carregando]").forEach((form) => form.addEventListener("submit", () => {
    // Botões com name (ex.: acao=restaurar) não são desabilitados: o navegador deixaria de enviar o valor.
    form.querySelectorAll("button:not([name])").forEach((b) => { b.disabled = true; });
    const b = document.getElementById("btn-enviar");
    if (b) b.textContent = "Consultando seguradoras...";
    const aviso = document.getElementById("carregando-cotacao");
    if (aviso) {
      aviso.hidden = false;
      const tempo = document.getElementById("carregando-tempo");
      const inicio = Date.now();
      setInterval(() => {
        const s = Math.floor((Date.now() - inicio) / 1000);
        if (tempo) tempo.textContent = `Tempo decorrido: ${s} s`;
      }, 1000);
    }
  }));
  // Ao voltar pelo botão "Voltar" do navegador, a página pode vir do cache com a camada aberta.
  window.addEventListener("pageshow", (ev) => {
    if (!ev.persisted) return;
    const aviso = document.getElementById("carregando-cotacao");
    if (aviso) aviso.hidden = true;
    document.querySelectorAll("form[data-carregando] button").forEach((b) => { b.disabled = false; });
    const b = document.getElementById("btn-enviar");
    if (b) b.textContent = "Enviar cotação";
  });
})();
