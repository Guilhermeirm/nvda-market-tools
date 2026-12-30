# -*- coding: utf-8 -*-
# Junta as fontes, os calculos e o que esta em disco.
#
# Regra principal: os dados so mudam na thread principal. As filas (rede.Executor) so
# baixam; o resultado volta por `despachar` (wx.CallAfter) e e guardado aqui. Por isso
# as telas podem ler tudo sem travas.
#
# As telas perguntam por ficha (criptomoedas) e ficha_moeda (moedas comuns). Elas usam so
# o que ja chegou, sem esperar a internet. Ha uma ficha so por moeda, para que o preco seja
# o mesmo em qualquer lugar do complemento.

import addonHandler
addonHandler.initTranslation()

import datetime as dt
import time
from decimal import Decimal

from . import alertas as ale
from . import calculos as calc
from . import carteira as car
from . import fontes as fon
from . import moedas
from . import periodos as per
from .rede import ErroFonte, Executor, log

USUARIO, FAVORITO, FUNDO = 0, 3, 9
ESPERA_24H = 5  # segundos de paciencia pelas 24 horas, antes de mostrar so o preco
VELHO = 600  # segundos: preco mais velho que isto e dito com o horario, sem variacao

# Estados de uma informacao que ainda nao tem valor
CALCULANDO, NAO_CALCULADO, INDISPONIVEL = "calculando", "nao_calculado", "indisponivel"
VIVO, REFERENCIA, CONVERTIDA = "vivo", "referencia", "convertida"


class Cotacao:
	"""Um preco, com tudo o que e preciso para apresenta-lo com honestidade."""

	def __init__(self, valor, moeda, fonte, momento=None, tipo=VIVO, data=None, cambio="", salvo=False,
			hora_da_consulta=False):
		self.valor, self.moeda, self.fonte, self.momento = valor, moeda, fonte, momento
		self.tipo, self.data, self.cambio, self.salvo = tipo, data, cambio, salvo
		# True quando a fonte nao informa o horario do preco.
		self.hora_da_consulta = hora_da_consulta

	def velha(self, agora):
		return self.momento is not None and agora - self.momento > VELHO


# Os nomes das fontes sao marcas, menos este.
_NOMES_DAS_FONTES = {fon.BancoCentral.nome: _("Central Bank of Brazil")}


def mensagem_de_erro(fonte, erro):
	"""Frase clara para a pessoa. O detalhe tecnico vai para o registro do NVDA."""
	textos = {
		"conexao": _("No connection to {fonte}. Check your internet."),
		"tempo": _("{fonte} took too long to answer."),
		"certificado": _("The secure connection to {fonte} failed. The cause may be the computer date, an antivirus or "
			"the network."),
		"limite": _("The {fonte} query limit was reached. Wait about a minute."),
		"chave": _("{fonte} rejected the key. Check it in the NVDA settings, Market Tools category."),
		"http": _("{fonte} is having problems right now. Try again later."),
		"resposta": _("{fonte} sent an answer I did not understand."),
		"inexistente": _("{fonte} does not have this data."),
	}
	return textos.get(erro.tipo, textos["resposta"]).format(fonte=_NOMES_DAS_FONTES.get(fonte, fonte))


class Servico:
	# Para periodos.py, que este modulo importa.
	USUARIO, FUNDO, CALCULANDO, INDISPONIVEL = USUARIO, FUNDO, CALCULANDO, INDISPONIVEL

	def __init__(self, dados, despachar, avisar=lambda texto: None, relogio=time.time, executor=Executor):
		self.dados, self.avisar, self._relogio = dados, avisar, relogio
		self.kraken, self.gecko = fon.Kraken(), fon.CoinGecko(dados.chave)
		self.frank, self.bcb = fon.Frankfurter(), fon.BancoCentral()
		self.fontes = {f.chave_fila: f for f in (self.kraken, self.gecko, self.frank, self.bcb)}
		# As velas em segundo plano tem fila propria: uma que demore nao segura os precos nem os
		# alertas. O ritmo de 1 pedido por segundo e da fonte, e vale para as duas filas juntas.
		self._filas = {n: executor(n, despachar) for n in list(self.fontes) + ["velas"]}
		self._saude = {n: {"falhas": 0, "bloqueada_ate": 0, "avisada": False, "erro": None,
			"falhas_fundo": 0, "fundo_ate": 0} for n in self.fontes}
		self.tocar = lambda: None # som curto de um alerta
		self.ao_mudar = None      # a janela aberta, se houver
		self.encerrado = False
		self.tabela = moedas.carregar_tabela()
		self._pares = None        # AssetPairs, so se precisar conferir uma moeda nova
		# O que a janela esta mostrando, para pedir so o necessario
		self.aba = ""
		self.vizinhanca = lambda: []
		self._limpar()
		self.alertas = ale.Alertas(self)
		self.periodos = per.Periodos(self)
		self.carteira = car.Carteira(self)

	def _limpar(self):
		"""Esquece tudo o que depende da moeda padrao."""
		self._geracao = getattr(self, "_geracao", 0) + 1
		self.mercado = {}         # id -> linha da CoinGecko, com "consultado"
		self.maiores = []         # ids das 100, em ordem
		self.graficos = {}        # id -> (momento, pontos da CoinGecko)
		self._pedindo = set()
		self._feito = {}          # chave da tarefa -> quando terminou bem
		if not hasattr(self, "ticker"):
			self.ticker = {}      # codigo do par -> preco da Kraken, com "consultado"
			self._perguntado = {} # pedido do par -> quando o preco foi pedido
			self.velas = {}       # pedido do par -> (momento, velas)
			self.series = None    # (momento, {moeda: [(data, taxa)]})
			self.series_desde = "9"  # primeira data pedida na serie
			self._dias_series = 40  # cobre os cerca de 30 dias de velas de 1 hora
			self.ptax = {}        # moeda -> (momento, boletim ou None)

	@property
	def moeda(self):
		return self.dados.moeda

	def agora(self):
		return self._relogio()

	def encerrar(self):
		self.encerrado, self.ao_mudar = True, None
		for f in self._filas.values():
			f.encerrar()
		self.dados.gravar()

	def preferencias(self, moeda, intervalo, chave, falar_foco=None, minima=None, som=None, informacoes=None):
		"""Aplica e grava as preferencias."""
		if chave != self.dados.chave:
			self.gecko.trocar_chave(chave)
			self._saude["coingecko"]["bloqueada_ate"] = 0
		if falar_foco is not None:
			self.dados.falar_foco, self.dados.minima = falar_foco, minima
		if som is not None:
			self.dados.som = som
		if informacoes is not None:
			self.dados.informacoes = informacoes
		mudou = moeda != self.dados.moeda
		self.dados.moeda, self.dados.intervalo, self.dados.chave = moeda, intervalo, chave
		if mudou:
			self._limpar()
		self.dados.gravar()
		self._mudou()

	# ---- Pedidos -------------------------------------------------------------

	def avisar_tela(self):
		self._mudou()

	def avisar_alerta(self, texto):
		if self.dados.som:
			self.tocar()
		self.avisar(texto)

	def livre(self, fonte):
		return self.agora() >= self._saude[fonte]["bloqueada_ate"]

	def _mudou(self):
		if self.ao_mudar:
			self.ao_mudar()

	def _pedir(self, fonte, prioridade, tarefa, guardar, fim=None):
		"""Baixa em segundo plano; `guardar` recebe o resultado e `fim`, o erro ou None."""
		geracao = self._geracao

		def volta(resultado, erro):
			if self.encerrado:
				return
			if erro is None and geracao == self._geracao:
				try:
					guardar(resultado)
				except Exception as e:
					log.warning("Market Tools: could not use the answer from %s", fonte, exc_info=True)
					erro = ErroFonte("resposta", type(e).__name__)
			if erro is None:
				self._recuperou(fonte, prioridade)
			else:
				self._falhou(fonte, erro, prioridade)
			if fim:
				fim(erro)
			self._mudou()
		self._filas["velas" if fonte == "kraken" and prioridade == FUNDO else fonte].pedir(prioridade, tarefa, volta)

	def _falhou(self, fonte, erro, prioridade):
		log.warning("Market Tools: source=%s error=%s detail=%s", self.fontes[fonte].nome, erro.tipo, erro.detalhe)
		s = self._saude[fonte]
		if prioridade == FUNDO:
			# So as velas esperam. Os precos e os alertas seguem, a nao ser que seja o limite.
			s["falhas_fundo"] += 1
			espera = max(erro.espera, min(600, 15 * 2 ** min(s["falhas_fundo"], 6)))
			s["fundo_ate"] = self.agora() + (0 if erro.tipo == "inexistente" else espera)
			if erro.tipo == "limite":
				s["bloqueada_ate"] = max(s["bloqueada_ate"], self.agora() + erro.espera)
			return
		s["erro"] = erro
		if prioridade == USUARIO or erro.tipo == "inexistente":
			return
		s["falhas"] += 1
		s["bloqueada_ate"] = self.agora() + max(erro.espera, min(
			120 if fonte in self.alertas.fontes() else 600, 15 * 2 ** min(s["falhas"], 6)))
		if s["falhas"] < 3:
			return
		avisadas = [o["avisada"] for o in self._saude.values()]
		if fonte in self.alertas.fontes():
			if "alertas" not in avisadas:
				s["avisada"] = "alertas"
				self.avisar(_("Alerts have no connection. {motivo} I will keep trying.").format(
					motivo=mensagem_de_erro(self.fontes[fonte].nome, erro)))
		# Uma queda de internet derruba todas as fontes: um aviso so, para todas.
		elif not any(avisadas):
			s["avisada"] = "precos"
			self.avisar(_("{motivo} Prices may be out of date. I will keep trying.").format(
				motivo=mensagem_de_erro(self.fontes[fonte].nome, erro)))

	def _recuperou(self, fonte, prioridade):
		s = self._saude[fonte]
		if prioridade == FUNDO:
			s["falhas_fundo"] = 0
			return
		if s["avisada"] == "alertas" and self.alertas.ligados():
			self.avisar(_("The connection is back. Alerts are working again."))
		elif s["avisada"]:
			self.avisar(_("{fonte} is answering again.").format(
				fonte=_NOMES_DAS_FONTES.get(self.fontes[fonte].nome, self.fontes[fonte].nome)))
		s.update(falhas=0, bloqueada_ate=0, avisada=False, erro=None)

	def erro_de(self, fonte):
		return self._saude[fonte]["erro"]

	def _juntar(self, pedidos, fim):
		"""Executa varios pedidos, cada um `pedido(terminou)`, e chama fim(erro) uma vez."""
		falta, primeiro = [len(pedidos)], [None]

		def terminou(erro=None):
			primeiro[0] = primeiro[0] or erro
			falta[0] -= 1
			if falta[0] == 0:
				fim(primeiro[0])
		if not pedidos:
			fim(None)
		for p in pedidos:
			p(terminou)

	# Cada metodo abaixo devolve um pedido para _juntar.

	def _q_ticker(self, pedidos, prio):
		inicio = self.agora()

		def guardar(r):
			agora = self.agora()
			if agora - inicio > ale.DEMORA:
				agora = inicio  # o PC dormiu no meio do pedido: o preco e de antes
			# Conta do inicio do pedido, e vale ate para um par que nao respondeu.
			self._perguntado.update(dict.fromkeys(pedidos, inicio))
			for codigo, t in r.items():
				antes = self.ticker.get(codigo)
				desde = antes["desde"] if antes and agora - antes["consultado"] <= VELHO else agora
				self.ticker[codigo] = dict(t, consultado=agora, desde=desde, inicio=inicio)
			self._guardar_precos()
			self.alertas.novos_precos(pedidos, r, inicio)
		return lambda fim: self._pedir("kraken", prio, lambda: self.kraken.ticker(pedidos), guardar, fim)

	def _q_velas(self, pedido, prio):
		def guardar(r):
			self.velas[pedido] = (self.agora(), r)

		def pedir(fim):
			def terminou(erro):
				if erro is not None and erro.tipo in ("inexistente", "resposta"):
					# Nao insistir: fica como indisponivel ate vencer.
					self.velas[pedido] = (self.agora(), [])
				fim(erro)
			self._pedir("kraken", prio, lambda: self.kraken.velas(pedido), guardar, terminou)
		return pedir

	def pedir_ohlc(self, pedido, intervalo, guardar):
		"""Velas para a conferencia dos alertas. Nao mexe em self.velas, que sao as da tela."""
		return lambda fim: self._pedir("kraken", FAVORITO, lambda: self.kraken.velas(pedido, intervalo), guardar, fim)

	def pedir_series(self, dias):
		self.alongar_series(dias)
		return self._q_series(FAVORITO)

	def alongar_series(self, dias):
		"""As proximas consultas de cambio do dia cobrem pelo menos estes dias."""
		self._dias_series = max(self._dias_series, dias)

	def series_cobrem(self, quando):
		return bool(self.series) and self.series_desde <= dt.datetime.fromtimestamp(quando, fon.UTC).date().isoformat()

	def _series_servem(self):
		return bool(self.series) and self.agora() - self.series[0] <= 6 * calc.HORA and self.series_cobrem(
			self.agora() - (self._dias_series - 2) * calc.DIA)

	def pedir_velas(self, pedido, intervalo, prio, guardar, fim):
		self._pedir("kraken", prio, lambda: self.kraken.velas(pedido, intervalo), guardar, fim)

	def pedindo_velas(self):
		return any(isinstance(c, tuple) and c[0] == "velas" for c in self._pedindo)

	def fundo_de_velas(self, chave, pedido):
		return self._fundo("kraken", ("velas",) + chave, 0, lambda: pedido, True)

	def pedir_horas(self, item):
		"""Velas de 1 hora de uma moeda, para 24 horas e 7 dias."""
		par = self.par(item)
		# Nas convertidas, a maxima e a minima saem destes dados: precisam ser mais novos.
		return bool(par) and self._fundo_velas(par[2], calc.HORA if par[0] == self.moeda else VELHO, FUNDO)

	def em_sequencia(self, pedidos, fim):
		"""Um pedido depois do outro; para no primeiro erro. fim(erro)"""
		if not pedidos:
			fim(None)
			return
		pedidos[0](lambda erro: fim(erro) if erro else self.em_sequencia(pedidos[1:], fim))

	def _q_taxas(self, prio):
		def guardar(r):
			self.dados.taxas = r
			self._feito["taxas"] = self.agora()
		return lambda fim: self._pedir("frankfurter", prio, self.frank.atual, guardar, fim)

	def _q_series(self, prio):
		desde = (dt.datetime.fromtimestamp(self.agora(), fon.UTC).date() - dt.timedelta(days=self._dias_series)).isoformat()

		def guardar(r):
			self.series, self.series_desde = (self.agora(), r), desde
		return lambda fim: self._pedir("frankfurter", prio, lambda: self.frank.serie(desde), guardar, fim)

	def _guardar_mercado(self, linhas):
		agora = self.agora()
		for l in linhas:
			l["nome"] = moedas.nome_falavel(l["nome"], l["sigla"], l["id"])
			self.mercado[l["id"]] = dict(l, consultado=agora)

	def _q_mercado(self, ids, prio):
		moeda = self.moeda
		return lambda fim: self._pedir("coingecko", prio, lambda: self.gecko.por_ids(moeda, ids),
			self._guardar_mercado, fim)

	def _q_grafico(self, id_moeda, prio):
		moeda = self.moeda

		def guardar(r):
			self.graficos[id_moeda] = (self.agora(), r)
		return lambda fim: self._pedir("coingecko", prio, lambda: self.gecko.pontos(id_moeda, moeda), guardar, fim)

	# ---- Favoritos -----------------------------------------------------------

	@property
	def favoritos(self):
		return self.dados.favoritos

	def favorito(self, tipo, id_moeda):
		return next((f for f in self.favoritos if f["tipo"] == tipo and f["id"] == id_moeda), None)

	def alternar_favorito(self, item):
		"""Devolve True se passou a ser favorito."""
		antigo = self.favorito(item["tipo"], item["id"])
		if antigo:
			self.favoritos.remove(antigo)
			self.dados.gravar()
			self._mudou()
			return False
		novo = {k: item[k] for k in ("tipo", "id", "sigla", "nome")}
		self.favoritos.append(novo)
		self.dados.gravar()
		if novo["tipo"] == "cripto" and novo["id"] not in self.tabela:
			self._conferir(novo)
		self._mudou()
		return True

	def _conferir(self, item):
		"""Moeda fora da tabela: so usa a Kraken se a sigla E o preco baterem."""
		gecko = {}

		def com_precos(erro):
			if erro is None:
				self._pedir("kraken", FAVORITO, buscar, guardar)

		def buscar():
			pares = self._pares or self.kraken.pares()
			self._pares = pares
			pedidos = [pares[(item["sigla"], c)][1] for c in ("EUR", "USD") if (item["sigla"], c) in pares]
			return moedas.conferir(item["sigla"], gecko, pares, self.kraken.ticker(pedidos)) if pedidos else None

		def guardar(achados):
			if achados and item in self.favoritos:
				item["kraken"] = achados
				self.dados.gravar()
		self._pedir("coingecko", FAVORITO, lambda: self.gecko.euro_e_dolar(item["id"]), gecko.update, com_precos)

	# ---- Pares e cambio ------------------------------------------------------

	# As contas abaixo valem para a moeda padrao; os alertas passam a moeda em que foram criados.

	def pares_de(self, item):
		"""Pares conferidos desta moeda na Kraken, ou {}."""
		if item["tipo"] != "cripto":
			return {}
		return self.tabela.get(item["id"]) or (self.favorito("cripto", item["id"]) or {}).get("kraken") or {}

	def par(self, item):
		"""(moeda do par, codigo, pedido) na Kraken, ou None. Prefere o par direto."""
		return self.par_de(self.pares_de(item), self.moeda)

	@staticmethod
	def par_de(pares, moeda):
		for cota in (moeda, "USD", "EUR"):
			if cota in pares:
				return cota, pares[cota]["codigo"], pares[cota]["pedido"]
		return None

	def cambio_kraken(self, cota, moeda=None):
		"""Entre euro e dolar, o cambio tambem vem da Kraken: ao vivo e hora a hora."""
		moeda = moeda or self.moeda
		return cota != moeda and moeda != "BRL"

	def fator_agora(self, cota, moeda=None):
		"""(quanto multiplicar, data do cambio ou None se for ao vivo), ou None."""
		if cota == (moeda or self.moeda):
			return Decimal(1), None
		if self.cambio_kraken(cota, moeda):
			t = self.ticker.get(fon.Kraken.EURUSD[1])
			if not t or self.agora() - t["consultado"] > VELHO:
				return None
			# Media entre compra e venda: em cambio, o ultimo negocio pode estar parado.
			return (1 / t["meio"] if cota == "USD" else t["meio"]), None
		return self._fator_da_serie(cota, self.agora())

	def _fator_da_serie(self, cota, quando):
		if not self.series:
			return None
		data = dt.datetime.fromtimestamp(quando, fon.UTC).date().isoformat()
		real = calc.taxa_em(self.series[1].get("BRL", []), data)
		base = (data, Decimal(1)) if cota == "USD" else calc.taxa_em(self.series[1].get(cota, []), data)
		return (real[1] / base[1], min(real[0], base[0])) if real and base else None

	def fator_em(self, cota, quando, moeda=None):
		"""Cambio DAQUELE momento. Sem isto, a variacao misturaria duas moedas."""
		if cota == (moeda or self.moeda):
			return Decimal(1)
		if self.cambio_kraken(cota, moeda):
			v = calc.valor_em(self.velas.get(fon.Kraken.EURUSD[0], (0, []))[1], quando)
			return None if v is None else (1 / v if cota == "USD" else v)
		f = self._fator_da_serie(cota, quando)
		return f and f[0]

	def _passado(self, par, quando):
		"""Preco antigo na moeda padrao, convertido com o cambio antigo."""
		v = calc.valor_em(self.velas.get(par[2], (0, []))[1], quando)
		f = self.fator_em(par[0], quando) if v is not None else None
		return None if f is None else v * f

	# ---- Fichas --------------------------------------------------------------

	def cotacao_kraken(self, item, par):
		t = self.ticker.get(par[1])
		f = self.fator_agora(par[0]) if t else None
		if f is None:
			return None
		cambio = "" if par[0] == self.moeda else ("vivo" if f[1] is None else f[1])
		return Cotacao(t["ultimo"] * f[0], self.moeda, "Kraken", t["consultado"],
			CONVERTIDA if cambio else VIVO, cambio=cambio, hora_da_consulta=True)

	def _guardar_precos(self):
		"""Ultimo preco da Kraken, para quando nao houver internet."""
		for item in self.favoritos:
			par = self.par(item)
			c = self.cotacao_kraken(item, par) if par else None
			if c:
				self.dados.precos[item["id"]] = {"valor": c.valor, "moeda": c.moeda, "momento": c.momento}

	def _estado(self, par):
		"""Por que falta uma variacao: ainda vem, ou nao vem?"""
		precisa = [par[2]] + ([fon.Kraken.EURUSD[0]] if self.cambio_kraken(par[0]) else [])
		if any(p not in self.velas for p in precisa) or (
				par[0] != self.moeda and self.moeda == "BRL" and not self.series):
			return INDISPONIVEL if self._saude["kraken"]["erro"] else CALCULANDO
		return INDISPONIVEL

	def _vazia(self, item):
		return {"item": item, "cotacao": None, "var24": None, "var7": NAO_CALCULADO, "max24": None, "min24": None,
			"volume24": None, "na_kraken": False, "valor_mercado": None, "posicao": None, "var7_fonte": "",
			"var7_quando": None, "mercado_quando": None}

	def ficha(self, item):
		"""A UNICA cotacao de uma criptomoeda: serve as duas abas, o espaco e o atalho.

		Preco e 24 horas vem sempre da mesma fonte. A ordem de escolha:
		1. Kraken, com preco E 24 horas prontos;
		2. CoinGecko;
		3. Kraken so com o preco, se nao da para esperar pelo resto;
		4. o ultimo preco conhecido, dito com o horario."""
		agora, par, m = self.agora(), self.par(item), self.mercado.get(item["id"])
		c = self.cotacao_kraken(item, par) if par else None
		kraken = None
		# Se a Kraken parar, sai dela assim que a CoinGecko tiver algo mais novo.
		if c and not c.velha(agora) and (agora - c.momento <= max(120, 3 * self.dados.intervalo)
				or not m or m["consultado"] < c.momento):
			kraken = self._ficha_kraken(item, par, c)
			if not isinstance(kraken["var24"], str):
				return kraken
		gecko = self._ficha_gecko(item, par, m)
		if gecko["cotacao"] and not gecko["cotacao"].velha(agora):
			return gecko
		if kraken:
			if kraken["var24"] == CALCULANDO and agora - self.ticker[par[1]]["desde"] < ESPERA_24H:
				gecko["cotacao"] = None  # as 24 horas chegam ja: evita mostrar e trocar em seguida
				return gecko
			return kraken
		salvo = self.dados.precos.get(item["id"])
		if c is None and par and salvo and salvo["moeda"] == self.moeda:
			c = Cotacao(salvo["valor"], self.moeda, "Kraken", salvo["momento"], salvo=True, hora_da_consulta=True)
		if c and (not gecko["cotacao"] or gecko["cotacao"].momento < c.momento):
			f = self._com_mercado(item)
			f["cotacao"], f["na_kraken"], f["var7"] = c, True, INDISPONIVEL
			return f
		return gecko

	def sem_resposta(self, item):
		"""True se nao ha preco e nao ha mais o que esperar."""
		if not self.par(item):
			return bool(self.erro_de("coingecko"))
		return bool(self.erro_de("kraken")) and (bool(self.erro_de("coingecko")) or "maiores" not in self._pedindo)

	def _com_mercado(self, item):
		"""Ficha vazia com o que so a CoinGecko tem: valor de mercado e ranking."""
		f, m = self._vazia(item), self.mercado.get(item["id"])
		if m:
			f["valor_mercado"], f["posicao"], f["mercado_quando"] = m["valor_mercado"], m["posicao"], m["consultado"]
		return f

	def _ficha_kraken(self, item, par, c):
		"""Preco, variacoes, maxima, minima e volume, tudo da Kraken."""
		f = self._com_mercado(item)
		f["var7_quando"] = c.momento
		f["cotacao"], f["na_kraken"], f["var7_fonte"] = c, True, "Kraken"
		estado = self._estado(par)
		for campo, segundos in (("var24", calc.DIA), ("var7", 7 * calc.DIA)):
			v = calc.variacao(c.valor, self._passado(par, c.momento - segundos))
			f[campo] = estado if v is None else v
		t = self.ticker[par[1]]
		if par[0] == self.moeda:
			f["max24"], f["min24"], f["volume24"] = t["max24"], t["min24"], t["volume24"]
		else:
			# Convertida: cada hora com o seu cambio, e nao a maxima em dolar com o cambio de agora.
			quando, velas = self.velas.get(par[2], (0, []))
			v = calc.converter_velas(calc.desde(velas, c.momento - calc.DIA), lambda q: self.fator_em(par[0], q))
			if c.momento - quando > 2 * VELHO:
				# Faltam as horas mais novas: a maxima pode ter sido nelas.
				f["max24"] = f["min24"] = f["volume24"] = estado if velas == [] else CALCULANDO
			elif v:
				f["max24"], f["min24"] = max([c.valor] + [x[2] for x in v]), min([c.valor] + [x[3] for x in v])
				f["volume24"] = sum(x[5] for x in v)
		return f

	def _ficha_gecko(self, item, par, m):
		"""Preco, variacao, maxima, minima e volume, tudo da CoinGecko."""
		f = self._com_mercado(item)
		if m:
			if m["preco"]:
				f["cotacao"] = Cotacao(m["preco"], self.moeda, "CoinGecko", m["momento"] or m["consultado"],
					hora_da_consulta=m["momento"] is None)
			f["var24"] = INDISPONIVEL if m["var24"] is None else m["var24"]
			for k in ("max24", "min24", "volume24"):
				f[k] = m[k]
		f["var7"], f["var7_fonte"] = self._semana(item)
		f["var7_quando"] = (self.velas.get(par[2], (None,)) if par else self.graficos.get(item["id"], (None,)))[0]
		return f

	def _semana(self, item):
		"""Variacao de 7 dias de uma moeda da lista, com preco novo e antigo da mesma fonte."""
		par, agora = self.par(item), self.agora()
		if par:
			quando, velas = self.velas.get(par[2], (0, []))
			if not velas or agora - quando > 2 * calc.HORA:
				return (INDISPONIVEL if quando and agora - quando <= calc.HORA else self._estado(par)
					if not velas else CALCULANDO), "Kraken"
			fator = self.fator_em(par[0], velas[-1][0])
			velho = self._passado(par, quando - 7 * calc.DIA)
			novo = velas[-1][4] * fator if fator and quando - velas[-1][0] <= 6 * calc.HORA else None
			v = calc.variacao(novo, velho)
			return (self._estado(par) if v is None else v), "Kraken"
		quando, pontos = self.graficos.get(item["id"], (0, []))
		if not quando or agora - quando > 2 * calc.HORA:
			return NAO_CALCULADO, "CoinGecko"
		v = calc.variacao(pontos[-1][1], calc.ponto_em(pontos, pontos[-1][0] - 7 * calc.DIA)) if pontos else None
		return (INDISPONIVEL if v is None else v), "CoinGecko"

	def ficha_moeda(self, codigo):
		"""Moeda comum: valor de referencia na moeda padrao."""
		r = self.converter(Decimal(1), codigo, self.moeda)
		return Cotacao(r[0], self.moeda, "Frankfurter", tipo=REFERENCIA, data=r[1]) if r else None

	def converter(self, valor, de, para):
		"""(resultado, data da cotacao) pela Frankfurter, ou None se faltar cotacao."""
		datas, taxas = [], []
		for m in (de, para):
			if m == "USD":
				taxas.append(Decimal(1))
			elif m in self.dados.taxas:
				taxas.append(self.dados.taxas[m][0])
				datas.append(self.dados.taxas[m][1])
			else:
				return None
		# Se as datas forem diferentes, vale a mais antiga.
		return valor / taxas[0] * taxas[1], min(datas) if datas else dt.date.today().isoformat()

	# ---- Segundo plano, so com a janela aberta -------------------------------

	def _fundo(self, fonte, chave, validade, criar_pedido, velas=False):
		"""Pede se venceu, se ja nao foi pedido e se a fonte nao esta em espera."""
		agora = self.agora()
		if chave in self._pedindo or agora < self._saude[fonte]["bloqueada_ate"] or (
				velas and agora < self._saude[fonte]["fundo_ate"]):
			return False
		if agora - self._feito.get(chave, float("-inf")) < validade:
			return False
		self._pedindo.add(chave)
		geracao = self._geracao

		def fim(erro):
			if geracao == self._geracao:
				self._pedindo.discard(chave)
				if erro is None:
					# Conta do inicio do pedido: a demora da resposta nao pode atrasar o proximo.
					self._feito[chave] = agora
		criar_pedido()(fim)
		return True

	def _velas_vencidas(self, pedido, validade):
		return self.agora() - self.velas.get(pedido, (0, []))[0] > validade

	def _fundo_velas(self, pedido, validade, prio):
		if self._velas_vencidas(pedido, validade):
			return self._fundo("kraken", ("velas", pedido), 0, lambda: self._q_velas(pedido, prio), prio == FUNDO)
		return False

	def _pedidos_de_preco(self, itens):
		"""O que pedir no Ticker para estes itens, com o cambio se for preciso."""
		pares = [p for p in map(self.par, itens) if p]
		pedidos = [p[2] for p in pares]
		if any(self.cambio_kraken(p[0]) for p in pares):
			pedidos.append(fon.Kraken.EURUSD[0])
		return pares, sorted(set(pedidos))

	def tique(self):
		"""Chamado de poucos em poucos segundos pela janela."""
		if self.encerrado or not self.moeda:
			return
		pares = [p for p in map(self.par, self.favoritos) if p]
		# Com a aba Criptos aberta, as moedas dela entram na mesma consulta dos favoritos.
		# A lista inteira, e nao so o que o filtro mostra: cada letra da busca mudaria o pedido.
		lista = []
		if self.aba == "criptos":
			lista = [self.item_cripto(i) for i in self.maiores] + self.vizinhanca()
		lista += self.periodos.comparando
		todos, pedidos = self._pedidos_de_preco(self.favoritos + lista)
		# Os alertas e a carteira entram na mesma consulta: nada e pedido duas vezes.
		fixos = {p[2] for p in pares} | self.alertas.pedidos() | self.carteira.pedidos()
		pedidos = sorted(set(pedidos) | fixos)
		vencidos = self._vencidos(pedidos)
		if vencidos:
			# Ao entrar em Criptos, pede so o que falta: os favoritos guardam o preco que a pessoa
			# acabou de ouvir. Quando vence um favorito, vai tudo junto e os horarios se igualam.
			juntos = not fixos or bool(fixos.intersection(vencidos))
			self._fundo("kraken", "ticker", 0, lambda: self._q_ticker(pedidos if juntos else vencidos, FAVORITO))
		if any(self.cambio_kraken(p[0]) for p in todos):
			self._fundo_velas(fon.Kraken.EURUSD[0], calc.HORA / 2, FAVORITO)
		for p in pares:
			self._fundo_velas(p[2], VELHO, FAVORITO)
		validade = 60 if self.gecko.chave else 120
		self._fundo("coingecko", "maiores", validade, self._q_maiores)
		fora = [f["id"] for f in self.favoritos if f["tipo"] == "cripto" and f["id"] not in self.maiores]
		if fora and "maiores" in self._feito:
			self._fundo("coingecko", ("fora", tuple(fora)), validade, lambda: self._q_mercado(fora, FAVORITO))
		self._fundo("frankfurter", "taxas", calc.HORA, lambda: self._q_taxas(FAVORITO))
		if self.moeda == "BRL" or self.alertas.precisa_de_series():
			self._fundo_series()
		self.alertas.continuar()
		if self.aba in ("favoritos", "criptos") or self.periodos.comparando:
			self.periodos.continuar(self.vizinhanca(), self.aba == "criptos")
		if self.aba == "moedas" or any(f["tipo"] == "moeda" for f in self.favoritos):
			self._proximo_boletim()

	def _vencidos(self, pedidos):
		return [p for p in pedidos if self.agora() - self._perguntado.get(p, 0) >= self.dados.intervalo]

	def _fundo_series(self):
		if not self._series_servem():
			self._fundo("frankfurter", "series", 0, lambda: self._q_series(FAVORITO))

	def tique_alertas(self):
		"""Com a janela fechada: so a Kraken, so os pares dos alertas, num pedido so, e o cambio
		do dia quando algum alerta em reais precisa dele. Com ela aberta, o tique ja faz isto."""
		if self.encerrado or self.ao_mudar:
			return
		pedidos = sorted(self.alertas.pedidos())
		if not pedidos:
			return
		if self.alertas.precisa_de_series():
			self._fundo_series()
		if self._vencidos(pedidos):
			self._fundo("kraken", "ticker", 0, lambda: self._q_ticker(pedidos, FAVORITO))
		self.alertas.continuar()

	def _q_maiores(self):
		moeda = self.moeda

		def guardar(linhas):
			self._guardar_mercado(linhas)
			self.maiores = [l["id"] for l in linhas]
		return lambda fim: self._pedir("coingecko", FAVORITO, lambda: self.gecko.maiores(moeda), guardar, fim)

	def _proximo_boletim(self):
		for m in fon.PTAX:
			if self.agora() - self.ptax.get(m, (0, None))[0] > calc.HORA:
				def guardar(r, m=m):
					self.ptax[m] = (self.agora(), r)
				self._fundo("bcb", "ptax", 0, lambda: lambda fim: self._pedir(
					"bcb", FAVORITO, lambda: self.bcb.ptax(m), guardar, fim))
				return

	def mudou_tela(self):
		"""Aproveita o momento em que algo chegou para pedir o proximo da fila."""
		# O tique pede os precos antes dos 7 dias: o que se ouve primeiro vem primeiro.
		if self.aba in ("criptos", "moedas") or self.periodos.comparando or self.periodos.visiveis():
			self.tique()

	# ---- Pedidos da pessoa ---------------------------------------------------

	def item_cripto(self, id_moeda):
		m = self.mercado[id_moeda]
		return {"tipo": "cripto", "id": id_moeda, "sigla": m["sigla"], "nome": m["nome"]}

	def atualizar(self, fim):
		"""F5: tudo de novo agora. fim(falhas), uma lista de (nome_da_fonte, erro)."""
		lista = self.vizinhanca() if self.aba == "criptos" else []
		_pares, pedidos = self._pedidos_de_preco(self.favoritos + lista)
		pedidos = sorted(set(pedidos) | self.alertas.pedidos() | self.carteira.pedidos())
		passos = [("coingecko", self._q_maiores()), ("frankfurter", self._q_taxas(USUARIO))]
		if pedidos:
			passos.append(("kraken", self._q_ticker(pedidos, USUARIO)))
		falhas = []

		def com_nome(fonte, pedido):
			def pedir(terminou):
				def volta(erro):
					if erro:
						falhas.append((self.fontes[fonte].nome, erro))
					terminou(erro)
				pedido(volta)
			return pedir
		self._juntar([com_nome(f, p) for f, p in passos], lambda erro: fim(falhas))

	def preparar_alertas(self, fim):
		"""Preco novo para a janela de criar alerta. fim(erro)"""
		passos = [self._q_ticker(sorted(self.alertas.pedidos()), USUARIO)]
		if self.alertas.precisa_de_series() and not self._series_servem():
			passos.append(self._q_series(USUARIO))
		self._juntar(passos, fim)

	def preparar_carteira(self, fim):
		"""Preco novo para comprar ou vender. fim(erro)"""
		self._juntar([self._q_ticker(sorted(self.carteira.pedidos()), USUARIO)], fim)

	def calcular_semana(self, item, fim):
		"""7 dias de uma moeda sem Kraken, so quando a pessoa pede."""
		self._q_grafico(item["id"], USUARIO)(fim)

	def buscar(self, texto, fim):
		"""Busca em todas as moedas da CoinGecko. fim(ids, erro)"""
		moeda, achados = self.moeda, []

		def tarefa():
			ids = self.gecko.buscar(texto)
			return self.gecko.por_ids(moeda, ids) if ids else []

		def guardar(linhas):
			self._guardar_mercado(linhas)
			achados.extend(l["id"] for l in linhas if l["preco"])
		self._pedir("coingecko", USUARIO, tarefa, guardar, lambda erro: fim(achados, erro))

	def preparar_favoritos(self, fim):
		"""Busca o que falta para falar os favoritos. fim(erro) uma vez."""
		agora, passos = self.agora(), []
		pares, pedidos = self._pedidos_de_preco(self.favoritos)
		velhos = [p for p in pares if agora - self.ticker.get(p[1], {}).get("consultado", 0) > 30]
		if velhos:
			passos.append(self._q_ticker(pedidos, USUARIO))
		# Para 24 horas servem dados de ate 20 horas: o preco antigo ja nao muda.
		precisa = [p[2] for p in pares]
		if any(self.cambio_kraken(p[0]) for p in pares):
			precisa.insert(0, fon.Kraken.EURUSD[0])
		passos += [self._q_velas(p, USUARIO) for p in precisa if self._velas_vencidas(p, 20 * calc.HORA)]
		if self.moeda == "BRL" and pares and not self._series_servem():
			passos.append(self._q_series(USUARIO))
		sem_kraken = [f["id"] for f in self.favoritos if f["tipo"] == "cripto" and not self.par(f)]
		if any(agora - self.mercado.get(i, {}).get("consultado", 0) > 120 for i in sem_kraken):
			passos.append(self._q_mercado(sem_kraken, USUARIO))
		if any(f["tipo"] == "moeda" for f in self.favoritos) and agora - self._feito.get("taxas", 0) > calc.HORA:
			passos.append(self._q_taxas(USUARIO))

		def pronto(erro):
			self.dados.gravar()
			fim(erro)
		self._juntar(passos, pronto)
		return bool(passos)

	def historico(self, item, periodo, fim):
		"""fim(resultado, erro, fonte). resultado: dias, periodo, var, fonte, quando, aproximado,
		convertido. Em 7 e 30 dias ha uma linha por dia; em 90, por semana; em 365 e 2 anos, por
		mes; em 5 anos, por trimestre; em tudo, por ano."""
		agora = self.agora()
		if item["tipo"] == "moeda":
			if periodo > 365:
				# A Frankfurter nao cobre tanto tempo: so com a Kraken.
				fim(self._historico([], periodo, INDISPONIVEL, "Frankfurter", agora, moeda_comum=True), None, "")
				return
			if periodo > 30:
				self.alongar_series(per.DIAS_DE_CAMBIO)
			novas = self._series_servem() and agora - self.series[0] < calc.HORA
			self._juntar([] if novas else [self._q_series(USUARIO)],
				lambda erro: fim(None if erro else self._dias_da_moeda(item["id"], periodo), erro, "Frankfurter"))
			return
		par = self.par(item)
		if not par:
			if periodo != 7:
				fim(self._historico([], periodo, INDISPONIVEL, "CoinGecko", agora, sem_kraken=True), None, "")
				return
			self._juntar([] if agora - self.graficos.get(item["id"], (0, []))[0] < 300 else
				[self._q_grafico(item["id"], USUARIO)],
				lambda erro: fim(None if erro else self._dias_do_grafico(item), erro, "CoinGecko"))
			return
		if periodo > 365 and self.moeda == "BRL":
			# O cambio de reais vem da Frankfurter, que nao cobre tanto tempo.
			fim(self._historico([], periodo, INDISPONIVEL, "Kraken", agora), None, "")
			return
		passos = []
		if periodo <= 30:
			precisa = [par[2]] + ([fon.Kraken.EURUSD[0]] if self.cambio_kraken(par[0]) else [])
			passos = [self._q_velas(p, USUARIO) for p in precisa if self._velas_vencidas(p, 300)]
		if periodo > 7:
			passos += self.periodos.passos_do_historico(par, periodo)
			if not self.periodos.cotacao(item):
				passos.append(self._q_ticker(self._pedidos_de_preco([item])[1], USUARIO))
		fonte = ["Kraken"]
		if par[0] != self.moeda and self.moeda == "BRL":
			if periodo > 30:
				self.alongar_series(per.DIAS_DE_CAMBIO)
			if not self._series_servem():
				serie = self._q_series(USUARIO)

				def pedir(terminou):
					def volta(erro):
						if erro:
							fonte[0] = "Frankfurter"
						terminou(erro)
					serie(volta)
				passos.append(pedir)
		self._juntar(passos, lambda erro: fim(None if erro else self._dias_da_kraken(item, par, periodo), erro, fonte[0]))

	@staticmethod
	def _historico(dias, periodo, var, fonte, quando, **mais):
		return dict({"dias": dias, "periodo": periodo, "var": var, "fonte": fonte, "quando": quando, "aproximado": False,
			"convertido": False, "sem_kraken": False, "moeda_comum": False}, **mais)

	def _dias_da_kraken(self, item, par, periodo):
		if periodo > 30:
			intervalo = per.INTERVALOS_DO_HISTORICO[periodo][0]
			dias, quando = self.periodos.linhas_do_historico(par, periodo), self.periodos.longas[(par[2], intervalo)][0]
		else:
			quando, velas = self.velas[par[2]]
			convertidas = calc.converter_velas(calc.desde(velas, self.agora() - (periodo + 1) * calc.DIA),
				lambda q: self.fator_em(par[0], q)) or []
			dias = calc.por_dia(convertidas, periodo, self.agora())
			if len(velas) >= 719 and len(dias) == periodo and convertidas:
				# 720 horas quase nao chegam a 30 dias: um primeiro dia pela metade fica de fora.
				meia_noite = dt.datetime.combine(dias[-1]["dia"], dt.time()).timestamp()
				if convertidas[0][0] > meia_noite:
					dias.pop()
		if periodo == 7:
			var = self._semana(item)[0]
		elif periodo in per.VAR_DO_PERIODO:
			var = self.periodos.valor(item, per.VAR_DO_PERIODO[periodo])
		elif periodo == per.TUDO:
			# Nao ha um "ha quantos dias" fixo: a variacao vai do primeiro dia disponivel ate agora.
			var = calc.variacao(dias[0]["fechamento"], dias[-1]["abertura"]) if dias else INDISPONIVEL
		else:
			var = self.periodos.variacao_historico(par, periodo)
		return self._historico(dias, periodo, var, "Kraken", quando, convertido=par[0] != self.moeda)

	def _dias_do_grafico(self, item):
		quando, pontos = self.graficos[item["id"]]
		return self._historico(calc.por_dia(calc.velas_de_pontos(pontos), 7, self.agora()), 7, self._semana(item)[0],
			"CoinGecko", quando, aproximado=True)

	def _dias_da_moeda(self, codigo, periodo):
		"""Moeda comum: so um valor por dia util."""
		series = self.series[1]
		datas = sorted({d for m in (codigo, self.moeda) for d, _t in series.get(m, [])})
		valores = []
		for d in datas:
			taxas = [(d, Decimal(1)) if m == "USD" else calc.taxa_em(series.get(m, []), d) for m in (codigo, self.moeda)]
			if all(taxas):
				valores.append((d, taxas[1][1] / taxas[0][1]))
		if not valores:
			return self._historico([], periodo, INDISPONIVEL, "Frankfurter", self.series[0], moeda_comum=True)
		limite = (dt.date.fromisoformat(valores[-1][0]) - dt.timedelta(days=periodo)).isoformat()
		antigo = calc.taxa_em(valores, limite)
		v = calc.variacao(valores[-1][1], antigo and antigo[1])
		dias = [(dt.date.fromisoformat(d), x) for d, x in valores if d > limite]
		if periodo > 30:
			dias = per.agrupar_por_periodo([(d, x, x, x, x, None) for d, x in dias], periodo, dias[-1][0])
		else:
			dias = [{"dia": d, "hoje": False, "fechamento": x} for d, x in reversed(dias)]
		return self._historico(dias, periodo, INDISPONIVEL if v is None else v, "Frankfurter", self.series[0],
			moeda_comum=True)

	def motivo_sem_simulacao(self, item):
		"""Por que {nome} nao aceita "E se eu tivesse comprado?", ou "" se aceita."""
		if item["tipo"] != "cripto":
			return _("Regular currencies cannot be simulated. This only works with cryptocurrencies.")
		if not self.pares_de(item):
			return _("{nome} cannot be simulated. This only works with coins that have a verified pair on "
				"Kraken.").format(nome=moedas.nome_falavel(item["nome"], item["sigla"], item["id"]))
		return ""

	def simular(self, item, periodo, investido, taxa, fim):
		"""fim(resultado, motivo). resultado: None se nao puder simular, com `motivo` dizendo
		por que; senao um dict para linhas.LinhaSimulacao. So funciona com um par
		confirmado na Kraken: nunca usa a CoinGecko, nem para 7 dias. taxa: fracao de 0 a 1,
		descontada na compra e na venda."""
		motivo = self.motivo_sem_simulacao(item)
		if motivo:
			fim(None, motivo)
			return
		par = self.par(item)

		def com_historico(h, erro, fonte):
			if erro:
				fim(None, mensagem_de_erro(fonte, erro))
				return
			if not h["dias"]:
				fim(None, _("There is not enough Kraken history for {nome} in this period.").format(nome=item["nome"]))
				return
			pedidos = [par[2]] + ([fon.Kraken.EURUSD[0]] if self.cambio_kraken(par[0]) else [])

			def com_preco(erro):
				if erro:
					fim(None, mensagem_de_erro("Kraken", erro))
					return
				f = self.fator_agora(par[0])
				t = self.ticker.get(par[1])
				venda = t["compra"] * f[0] if t and f else None
				if venda is None:
					fim(None, _("I do not have the current Kraken price yet. Try again in a few seconds."))
					return
				compra = h["dias"][-1]["abertura"]
				fim({
					"nome": item["nome"], "moeda": self.moeda, "data_compra": h["dias"][-1]["dia"],
					"investido": investido, "preco_compra": compra, "preco_venda": venda,
					"resultado": calc.resultado_de_compra(investido, compra, venda, taxa),
					"pior_queda": calc.pior_queda(h["dias"]),
				}, None)
			self._juntar([self._q_ticker(pedidos, USUARIO)], com_preco)
		self.historico(item, periodo, com_historico)

	def simular_mensal(self, item, periodo, mensal, taxa, fim):
		"""fim(resultado, motivo). Uma compra de `mensal` no primeiro dia de cada mes do
		periodo, pela abertura daquele dia; vende tudo de uma vez, pelo preco de agora. So
		funciona com `periodo` em per.PERIODOS_MENSAIS, e com as mesmas restricoes de simular():
		par confirmado na Kraken, nunca CoinGecko, e nao com periodo longo em reais."""
		motivo = self.motivo_sem_simulacao(item)
		if motivo:
			fim(None, motivo)
			return
		if periodo > 365 and self.moeda == "BRL":
			fim(None, _("There is not enough Kraken history for {nome} in this period.").format(nome=item["nome"]))
			return
		par = self.par(item)

		def com_velas(erro):
			if erro:
				fim(None, mensagem_de_erro("Kraken", erro))
				return
			dias = self.periodos.dias_por_mes(par, periodo)
			if not dias:
				fim(None, _("There is not enough Kraken history for {nome} in this period.").format(nome=item["nome"]))
				return
			pedidos = [par[2]] + ([fon.Kraken.EURUSD[0]] if self.cambio_kraken(par[0]) else [])

			def com_preco(erro):
				if erro:
					fim(None, mensagem_de_erro("Kraken", erro))
					return
				f = self.fator_agora(par[0])
				t = self.ticker.get(par[1])
				venda = t["compra"] * f[0] if t and f else None
				if venda is None:
					fim(None, _("I do not have the current Kraken price yet. Try again in a few seconds."))
					return
				investido, preco_medio, resultado = calc.resultado_de_compras_mensais(mensal, dias, venda, taxa)
				fim({
					"nome": item["nome"], "moeda": self.moeda, "data_compra": dias[-1]["dia"], "mensal": mensal,
					"compras": len(dias), "investido": investido, "preco_medio": preco_medio, "preco_venda": venda,
					"resultado": resultado, "pior_queda": calc.pior_queda(dias),
				}, None)
			self._juntar([self._q_ticker(pedidos, USUARIO)], com_preco)
		self._juntar(self.periodos.passos_do_historico(par, periodo), com_velas)

	def comparar_posicao(self, id_moeda, fim):
		"""fim(resultado, motivo). resultado: None se nao puder comparar, com `motivo` dizendo
		por que; senao um dict para linhas.LinhaComparacao. Compara uma posicao da carteira,
		comprada aos poucos, com uma compra unica na data da primeira compra daquela moeda.
		Precisa de um preco novo da Kraken, pedido antes com preparar_carteira()."""
		p = self.carteira.posicao(id_moeda)
		if not p:
			fim(None, _("You do not have this coin in your wallet anymore."))
			return
		item = p["item"]
		motivo = self.carteira.motivo_sem_operar(item)
		if motivo:
			fim(None, motivo)
			return
		par = self.par(item)
		preco_agora = self.carteira.preco_venda(item)
		if preco_agora is None:
			fim(None, _("I do not have the current Kraken price yet. Try again in a few seconds."))
			return
		desde = p["quando"]
		velas = []
		intervalo = ale.intervalo_para(desde, self.agora())

		def com_velas(erro):
			if erro:
				fim(None, mensagem_de_erro("Kraken", erro))
				return
			preco_na_data = calc.preco_em(velas, desde)
			if preco_na_data is None:
				fim(None, _("I do not have the Kraken price from that date anymore."))
				return
			fim({
				"nome": item["nome"], "moeda": self.moeda, "quando": dt.datetime.fromtimestamp(desde).date(),
				"custo": p["custo"], "preco_na_data": preco_na_data, "preco_agora": preco_agora,
				"valor_real": preco_agora * p["quantidade"],
				"resultado_hipotetico": calc.resultado_de_compra(p["custo"], preco_na_data, preco_agora, Decimal(0)),
			}, None)
		self._juntar([self.pedir_ohlc(par[2], intervalo, velas.extend)], com_velas)
