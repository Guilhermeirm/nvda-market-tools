# -*- coding: utf-8 -*-
# Alertas de preco. Roda na thread principal, como o servico: aqui nada espera a internet.
#
# O caminho de um preco: o servico pede o Ticker da Kraken (com a janela aberta ou fechada)
# e entrega a resposta em novos_precos(). So dai sai um disparo. Preco guardado, velho ou da
# CoinGecko nunca chega aqui.
#
# Depois de uma pausa (PC suspenso, NVDA fechado, queda de rede), o primeiro preco novo
# abre uma conferencia: o OHLC da Kraken diz se o alvo foi atingido enquanto ninguem olhava.
# Na duvida, nada e afirmado.

import addonHandler
addonHandler.initTranslation()

import bisect
import datetime as dt
import time
import uuid
from decimal import Decimal, InvalidOperation

from . import fontes as fon
from . import moedas
from . import numeros as num
from .rede import log

SOBE, DESCE = "sobe", "desce"
PAUSA = 300                  # segundos sem verificar a partir dos quais se confere o passado
REARME = Decimal("0.005")    # o preco precisa se afastar 0,5% do alvo para o alerta valer de novo
DEMORA = 60                  # resposta que levou mais que isto atravessou uma suspensao: e velha
INTERVALOS = (1, 5, 15, 30, 60, 240, 1440, 10080, 21600)  # minutos, os que a Kraken aceita
MAX_VELAS = 720
MAX_DISPAROS = 100
MAX_TENTATIVAS = 3


# ---- Contas, sem estado ------------------------------------------------------

def cumpre(a, valor):
	return valor >= a["alvo"] if a["sentido"] == SOBE else valor <= a["alvo"]


def afastou(a, valor):
	return valor <= a["alvo"] * (1 - REARME) if a["sentido"] == SOBE else valor >= a["alvo"] * (1 + REARME)


def intervalo_para(desde, agora):
	"""Menor vela, em minutos, com que 720 velas cobrem o periodo inteiro."""
	for minutos in INTERVALOS:
		s = minutos * 60
		# Uma vela de folga: outra pode comecar entre esta conta e a resposta.
		if agora // s - desde // s + 1 < MAX_VELAS:
			return minutos
	return INTERVALOS[-1]


def percorrer(a, faixas, desde):
	"""Passa pelas velas na ordem. `faixas`: [(inicio, maximo, minimo)] na moeda do alerta.

	Devolve (quando bateu ou None, valor extremo desde entao, armado no final). Dentro de uma
	vela nao se sabe o que veio antes, a maxima ou a minima: por isso um alerta que precisa
	rearmar so pode bater numa vela seguinte."""
	armado, quando, extremo = a["armado"], None, None
	for inicio, maximo, minimo in faixas:
		if inicio < desde:
			continue  # comecou antes: o alvo pode ter sido atingido antes da ultima verificacao
		favor, contra = (maximo, minimo) if a["sentido"] == SOBE else (minimo, maximo)
		if armado and cumpre(a, favor):
			quando, armado = quando or inicio, False
		elif not armado and afastou(a, contra):
			armado = True
		if quando:
			extremo = favor if extremo is None else (max if a["sentido"] == SOBE else min)(extremo, favor)
	return quando, extremo, armado


# ---- Disco -------------------------------------------------------------------

_DECIMAIS = ("alvo", "valor", "porcento", "partida")


def para_disco(lista):
	return [{k: str(v) if k in _DECIMAIS and v is not None else v for k, v in a.items()} for a in lista]


def _ler(d, campos):
	"""Um alerta ou disparo do arquivo, conferido campo a campo; None se estiver estragado."""
	try:
		saida = {k: conv(d[k]) for k, conv in campos.items()}
		if saida["sentido"] not in (SOBE, DESCE) or saida["moeda"] not in moedas.MOEDAS_PADRAO or saida["alvo"] <= 0:
			return None
		if any(not isinstance(saida["item"].get(k), str) for k in ("tipo", "id", "sigla", "nome")):
			return None
		for par in saida.get("kraken", {}).values():
			par["codigo"], par["pedido"]
		# Nos alertas por porcentagem. Um arquivo da 0.2 nao tem estes campos: sao todos por valor.
		for k in ("porcento", "partida"):
			saida[k] = Decimal(d[k]) if d.get(k) is not None else None
		return saida
	except (KeyError, TypeError, ValueError, AttributeError, InvalidOperation):
		return None


_COMUNS = {"id": str, "item": dict, "moeda": str, "sentido": str, "alvo": Decimal, "criado": float, "kraken": dict}
_ALERTA = dict(_COMUNS, repetir=bool, pausado=bool, armado=bool, verificado=float)
_DISPARO = dict(_COMUNS, alerta=str, valor=Decimal, quando=float, precisao=int, pausa=bool, aproximado=bool)


def do_disco(lista, campos):
	lidos = [_ler(d, campos) for d in lista] if isinstance(lista, list) else []
	if None in lidos:
		log.warning("Market Tools: %d damaged alert entries were skipped", lidos.count(None))
	return [a for a in lidos if a]


def alertas_do_disco(lista):
	return do_disco(lista, _ALERTA)


def disparos_do_disco(lista):
	return do_disco(lista, _DISPARO)[:MAX_DISPAROS]


# ---- Textos ------------------------------------------------------------------

def nome_de(a):
	i = a["item"]
	return moedas.nome_falavel(i["nome"], i["sigla"], i["id"])


def alvo_txt(a):
	return num.exato(a["alvo"], a["moeda"])


def alvo_por_porcento(sentido, porcento, partida):
	"""Alvo arredondado como dinheiro; em moedas que valem centavos, seis algarismos."""
	alvo = partida * (1 + (porcento if sentido == SOBE else -porcento) / 100)
	return round(alvo, 2 if alvo >= 1 else 5 - alvo.adjusted())


def partida_txt(a):
	"""Preco de partida com as casas que entraram na conta: quem refizer "45.822,50 mais 0,5%" precisa
	chegar ao alvo falado. Ate seis algarismos, e sempre os centavos."""
	partida = a["partida"]
	partida = round(partida, max(2, 5 - partida.adjusted()))
	return num.preco(partida, a["moeda"], num.casas_de(partida))


def origem_txt(a):
	"""De onde saiu o alvo de um alerta por porcentagem; vazio nos outros."""
	if not a.get("porcento"):
		return ""
	# Translators: a percentage alert. Example: "falls 5% from 45,500 dollars"
	return (_("rises {porcento} from {partida}") if a["sentido"] == SOBE else _("falls {porcento} from {partida}")).format(
		porcento=num.por_cento(a["porcento"]), partida=partida_txt(a))


def valor_txt(a, valor):
	"""Com ao menos as casas do alvo: "chegou a 46.000, seu alvo era 45.999,50" confundiria."""
	return num.preco(valor, a["moeda"], num.casas_de(a["alvo"]))


def condicao_txt(a):
	if a.get("porcento"):
		return _("{origem}, target {alvo}").format(origem=origem_txt(a), alvo=alvo_txt(a))
	# Translators: condition of an alert. Example: "rises to 46,000 dollars"
	return (_("rises to {alvo}") if a["sentido"] == SOBE else _("falls to {alvo}")).format(alvo=alvo_txt(a))


def _chegou(a, valor):
	# Translators: sentence of an alert that went off
	texto = _("{nome} reached {valor}. Your target was {alvo}.") if a["sentido"] == SOBE else _(
		"{nome} fell to {valor}. Your target was {alvo}.")
	alvo = alvo_txt(a)
	if a.get("porcento"):
		alvo = "%s, %s" % (alvo, origem_txt(a))
	return texto.format(nome=nome_de(a), valor=valor_txt(a, valor), alvo=alvo)


# ---- O motor -----------------------------------------------------------------

class Alertas:
	def __init__(self, servico):
		self._s = servico
		self.em_edicao = None     # (pares, moeda) da janela de criar alerta, para o preco seguir vivo
		self.ao_ligar = lambda: None  # avisa o complemento que pode precisar do temporizador
		self._conferindo = {}     # id do alerta -> desde quando conferir
		self._tentativas = 0
		self._em_curso = False
		self._falas, self._falas_pausa, self._falhas = [], [], []
		self._cambios = {}        # intervalo -> (momento, velas do euro em dolar)
		self._ausencias = {}      # codigo do par -> respostas seguidas sem ele
		self._gravado = 0
		self._sujo = False

	# ---- Consulta ----

	@property
	def lista(self):
		return self._s.dados.alertas

	@property
	def disparos(self):
		return self._s.dados.disparos

	def ligados(self):
		return [a for a in self.lista if not a["pausado"]]

	def buscar(self, id_alerta):
		return next((a for a in self.lista if a["id"] == id_alerta), None)

	def par(self, a):
		return self._s.par_de(a["kraken"], a["moeda"])

	def _observados(self):
		"""Os ligados; com a aba Acompanhamento aberta, tambem os pausados e os disparados,
		so para mostrar o preco atual deles."""
		return self.lista + self.disparos if self._s.aba == "alertas" else self.ligados()

	def pedidos(self):
		"""O que pedir no Ticker: os pares dos alertas ligados e o cambio que eles usam."""
		saida = set()
		alvos = [(a["kraken"], a["moeda"]) for a in self._observados()]
		for pares, moeda in alvos + ([self.em_edicao] if self.em_edicao else []):
			par = self._s.par_de(pares, moeda)
			if par:
				saida.add(par[2])
				if self._s.cambio_kraken(par[0], moeda):
					saida.add(fon.Kraken.EURUSD[0])
		return saida

	def _cambio_diario(self, a):
		par = self.par(a)
		return bool(par) and par[0] != a["moeda"] and not self._s.cambio_kraken(par[0], a["moeda"])

	def precisa_de_series(self):
		return any(self._cambio_diario(a) for a in self._observados()) or bool(
			self.em_edicao and self.em_edicao[1] == "BRL")

	def fontes(self):
		"""Fontes sem as quais os alertas ligados nao funcionam."""
		if not self.ligados():
			return ()
		return ("kraken", "frankfurter") if any(map(self._cambio_diario, self.ligados())) else ("kraken",)

	def valor_agora(self, a):
		"""Preco novo da Kraken na moeda do alerta, ou None. Nunca um preco guardado."""
		s, par = self._s, self.par(a)
		limite = 90 + s.dados.intervalo
		t = par and s.ticker.get(par[1])
		if not t or s.agora() - t["inicio"] > limite:
			return None
		if s.cambio_kraken(par[0], a["moeda"]):
			c = s.ticker.get(fon.Kraken.EURUSD[1])
			if not c or s.agora() - c["inicio"] > limite:
				return None
		elif par[0] != a["moeda"] and (not s.series or s.agora() - s.series[0] > 86400):
			return None
		f = s.fator_agora(par[0], a["moeda"])
		return t["ultimo"] * f[0] if f else None

	def estado(self, a):
		agora = self._s.agora()
		if a["pausado"]:
			return _("paused")
		if a["id"] in self._conferindo:
			return _("checking the period without alerts")
		if agora - a["verificado"] > self._pausa():
			# Translators: state of an alert that could not be checked recently
			return _("not checked since {hora}").format(hora=num.momento(a["verificado"], agora))
		if not a["armado"]:
			return _("active, waiting for the price to move away from the target")
		return _("active")

	def _pausa(self):
		# Com um intervalo longo, a espera normal entre duas verificacoes nao e uma pausa.
		return max(PAUSA, self._s.dados.intervalo * 3 // 2)

	# ---- Criar e mudar ----

	def motivo_de_recusa(self, item):
		"""Por que esta moeda nao aceita alerta, ou "" se aceita."""
		if item["tipo"] != "cripto":
			return _("Regular currencies cannot have alerts: the reference rate changes only once per business day.")
		if self._s.pares_de(item):
			return ""
		texto = _("{nome} cannot have an alert. Alerts use only Kraken prices, and Kraken has no verified pair for"
			" this coin.")
		if not self._s.favorito("cripto", item["id"]):
			texto += " " + _("If you add the coin to your favorites, the add-on checks again whether Kraken has it.")
		return texto.format(nome=moedas.nome_falavel(item["nome"], item["sigla"], item["id"]))

	def modelo(self, item, moeda=None):
		"""Alerta ainda nao criado, para consultar o preco."""
		return {"item": {k: item[k] for k in ("tipo", "id", "sigla", "nome")}, "kraken": self._s.pares_de(item),
			"moeda": moeda or self._s.moeda}

	def aviso_de_cambio(self, a):
		if not self._cambio_diario(a):
			return ""
		return _("The price in reais uses the live dollar price from Kraken and the daily exchange rate from "
			"Frankfurter. The alert may go off a little before or after the real value.")

	def _recusar(self, a):
		"""Motivo para nao criar ou salvar, ou ""."""
		if any(o is not a and o["id"] != a.get("id") and (o["item"]["id"], o["moeda"], o["sentido"], o["alvo"]) == (
				a["item"]["id"], a["moeda"], a["sentido"], a["alvo"]) for o in self.lista):
			return _("There is already an alert just like this one.")
		valor = self.valor_agora(a)
		if valor is None:
			return _("I do not have the current Kraken price yet. Try again in a few seconds.")
		if cumpre(a, valor):
			return (_("The price is already {valor}, at or above that target. Choose a higher value, or the falls to "
				"option.")
				if a["sentido"] == SOBE else
				_("The price is already {valor}, at or below that target. Choose a lower value, or the rises to "
					"option.")
				).format(valor=valor_txt(a, valor))
		return ""

	def _alvo(self, a, sentido, valor, por_porcento):
		"""({alvo, porcento, partida}, motivo). Uma porcentagem vira um alvo em dinheiro, e dai em
		diante o alerta e igual aos outros. Ao editar, a partida continua a da criacao."""
		if not valor or valor <= 0:
			return None, (_("Type a percentage greater than zero, for example 5 or 2.5.") if por_porcento else
				_("Type a value greater than zero, for example 100 or 12.50."))
		if not por_porcento:
			return {"alvo": valor, "porcento": None, "partida": None}, ""
		if sentido == DESCE and valor >= 100:
			return None, _("A price cannot fall 100% or more. Type a smaller percentage.")
		partida = a.get("partida") or self.valor_agora(a)
		if partida is None:
			return None, _("I do not have the current Kraken price yet. Try again in a few seconds.")
		return {"alvo": alvo_por_porcento(sentido, valor, partida), "porcento": valor, "partida": partida}, ""

	def criar(self, modelo, sentido, valor, repetir, por_porcento=False):
		"""Devolve "" se criou, ou o motivo de nao ter criado. `valor`: o alvo ou a porcentagem."""
		agora = self._s.agora()
		alvo, motivo = self._alvo(modelo, sentido, valor, por_porcento)
		if motivo:
			return motivo
		a = dict(modelo, id=uuid.uuid4().hex, sentido=sentido, repetir=repetir, criado=agora,
			pausado=False, armado=True, verificado=agora, **alvo)
		motivo = self._recusar(a)
		if not motivo:
			self.lista.append(a)
			self._mudou()
		return motivo

	def editar(self, a, sentido, valor, repetir, por_porcento=False):
		alvo, motivo = self._alvo(a, sentido, valor, por_porcento)
		if motivo:
			return motivo
		novo = dict(a, sentido=sentido, repetir=repetir, **alvo)
		motivo = self._recusar(novo)
		if not motivo:
			a.update(novo, armado=True, verificado=self._s.agora())
			self._conferindo.pop(a["id"], None)
			self._mudou()
		return motivo

	def pausar(self, a, pausar):
		a["pausado"] = pausar
		self._conferindo.pop(a["id"], None)
		if not pausar:
			a["verificado"] = self._s.agora()  # o tempo pausado pela pessoa nao e conferido
		self._mudou()

	def pausar_todos(self, pausar):
		for a in self.lista:
			if a["pausado"] != pausar:
				self.pausar(a, pausar)

	def excluir(self, a):
		if a in self.lista:
			self.lista.remove(a)
			self._conferindo.pop(a["id"], None)
			self._mudou()

	def excluir_disparo(self, d):
		if d in self.disparos:
			self.disparos.remove(d)
			self._mudou()

	def limpar_disparos(self):
		del self.disparos[:]
		self._mudou()

	def _mudou(self):
		self._sujo = False
		self._gravado = self._s.agora()
		self._s.dados.gravar()
		self.ao_ligar()
		self._s.avisar_tela()

	# ---- Preco novo ----

	def novos_precos(self, pedidos, codigos, inicio):
		"""O servico chama a cada resposta boa do Ticker."""
		agora = self._s.agora()
		if not 0 <= agora - inicio <= DEMORA:
			return
		notados = set()
		for a in self.ligados():
			par = self.par(a)
			if not par or par[2] not in pedidos:
				continue
			if par[1] not in notados:
				notados.add(par[1])
				self._notar_ausencia(a, par[1], par[1] in codigos)
			valor = self.valor_agora(a) if par[1] in codigos else None
			if valor is None:
				continue
			if a["id"] in self._conferindo:
				# O OHLC esta falhando, mas o alvo esta cumprido agora: isso nao pode esperar.
				if self._tentativas and a["armado"] and cumpre(a, valor):
					del self._conferindo[a["id"]]
					self._avaliar(a, valor)
			elif agora - a["verificado"] > self._pausa():
				self._conferindo[a["id"]] = a["verificado"]
			else:
				self._avaliar(a, valor)
		self.continuar()
		if self._sujo or agora - self._gravado > 60:
			self._sujo, self._gravado = False, agora
			self._s.dados.gravar()

	def _notar_ausencia(self, a, codigo, veio):
		n = self._ausencias[codigo] = 0 if veio else self._ausencias.get(codigo, 0) + 1
		if n == 3:
			self._s.avisar(_("Kraken stopped reporting the price of {nome}. The alert for this coin is not being checked.")
				.format(nome=nome_de(a)))

	def _avaliar(self, a, valor):
		a["verificado"] = self._s.agora()
		if not a["armado"]:
			if afastou(a, valor):
				a["armado"] = self._sujo = True
		elif cumpre(a, valor):
			self._falas.append(_chegou(a, valor))
			self._registrar(a, valor, a["verificado"], 0, False)

	def _registrar(self, a, valor, quando, precisao, pausa):
		"""Vai para o historico. O alerta comum acaba aqui; o que repete espera rearmar."""
		d = {k: a.get(k) for k in list(_COMUNS) + ["porcento", "partida"]}
		d.update(id=uuid.uuid4().hex, alerta=a["id"], valor=valor, quando=quando, precisao=precisao, pausa=pausa,
			aproximado=pausa and self.par(a)[0] != a["moeda"])
		self.disparos.insert(0, d)
		del self.disparos[MAX_DISPAROS:]
		if a["repetir"]:
			a["armado"] = False
		else:
			self.lista.remove(a)
			self.ao_ligar()
		self._sujo = True

	# ---- Conferencia do periodo parado ----

	def continuar(self):
		"""Confere a proxima moeda, uma por vez. Chamado a cada preco novo e a cada tique."""
		if self._em_curso:
			return
		ids = {a["id"] for a in self.ligados()}
		self._conferindo = {i: d for i, d in self._conferindo.items() if i in ids}
		if not self._conferindo:
			self._tentativas = 0
			self._falar()
			return
		if not self._s.livre("kraken"):
			self._falar()
			return
		primeiro = self.par(self.buscar(next(iter(self._conferindo))))
		grupo = [a for a in self.ligados() if a["id"] in self._conferindo and self.par(a)[2] == primeiro[2]]
		agora = self._s.agora()
		desde = min(self._conferindo[a["id"]] for a in grupo)
		intervalo = intervalo_para(desde, agora)
		velas, passos = [], [self._s.pedir_ohlc(primeiro[2], intervalo, lambda r: velas.extend(r))]
		if any(self._s.cambio_kraken(primeiro[0], a["moeda"]) for a in grupo):
			quando, dados = self._cambios.get(intervalo, (0, []))
			if agora - quando > 120 or not dados or dados[0][0] > desde:
				passos.append(self._s.pedir_ohlc(fon.Kraken.EURUSD[0], intervalo,
					lambda r: self._cambios.update({intervalo: (self._s.agora(), r)})))
		if any(self._cambio_diario(a) for a in grupo):
			data = dt.datetime.fromtimestamp(desde, fon.UTC).date().isoformat()
			if not self._s.series or self._s.series[1].get("BRL", [("9",)])[0][0] > data:
				passos.append(self._s.pedir_series(int((agora - desde) // 86400) + 10))
		self._em_curso = True
		self._s.em_sequencia(passos, lambda erro: self._conferido(grupo, velas, intervalo, erro, agora))

	def _conferido(self, grupo, velas, intervalo, erro, inicio):
		self._em_curso = False
		if erro is None and self._s.agora() - inicio > DEMORA * 2:
			self.continuar()  # o PC dormiu no meio da consulta: ela nao cobre o periodo todo
			return
		# Durante a consulta a pessoa pode ter pausado, editado ou excluido.
		grupo = [a for a in grupo if a["id"] in self._conferindo and a in self.lista and not a["pausado"]]
		if erro is not None:
			self._tentativas += 1
			if self._tentativas < MAX_TENTATIVAS and erro.tipo not in ("inexistente", "resposta"):
				self._falar()
				return  # tenta de novo quando a fonte sair da espera
			nomes = sorted({nome_de(a) for a in grupo})
			if nomes:
				self._falhas.append(_("I could not check whether the target for {nomes} was reached while the alerts were not running.").format(nomes=", ".join(nomes)))
		self._tentativas = 0
		for a in grupo:
			desde = self._conferindo.pop(a["id"])
			valor = self.valor_agora(a)
			quando = None
			if erro is None:
				quando, extremo, a["armado"] = percorrer(a, self._faixas(a, velas, intervalo), desde)
			if quando is None:
				if valor is not None:
					self._avaliar(a, valor)
			else:
				self._disparar_pausa(a, extremo, quando, intervalo, valor)
			a["verificado"] = self._s.agora()
		self._sujo = True
		self._s.avisar_tela()
		self.continuar()

	def _disparar_pausa(self, a, extremo, quando, intervalo, valor):
		"""Uma mensagem so, mesmo que o preco de agora tambem cumpra o alvo."""
		armado = a["armado"]
		texto = _chegou(a, extremo)
		if valor is not None:
			# Translators: current price, at the end of the notice about a target reached while alerts were not running
			texto += " " + _("It is now at {valor}.").format(valor=valor_txt(a, valor))
			armado = False if cumpre(a, valor) else armado or afastou(a, valor)
		if self._cambio_diario(a):
			texto += " " + _("The value for that period is approximate because of the exchange rate.")
		self._falas_pausa.append(texto)
		self._registrar(a, extremo, quando, intervalo, True)
		a["armado"] = armado

	def _faixas(self, a, velas, intervalo):
		"""[(inicio, maximo, minimo)] na moeda do alerta. Em valor convertido, usa o cambio da
		propria vela que torna a afirmacao certa: a maxima real foi no minimo esta."""
		s, cota, segundos = self._s, self.par(a)[0], intervalo * 60
		cambio = self._cambios.get(intervalo, (0, []))[1]
		inicios = [v[0] for v in cambio]
		saida = []
		for v in velas:
			if cota == a["moeda"]:
				menor = maior = Decimal(1)
			elif s.cambio_kraken(cota, a["moeda"]):
				i = bisect.bisect_right(inicios, v[0]) - 1
				if i < 0 or v[0] - inicios[i] > max(3600, segundos):
					continue
				alta, baixa = cambio[i][2], cambio[i][3]
				menor, maior = (1 / alta, 1 / baixa) if cota == "USD" else (baixa, alta)
			else:
				dias = [s.fator_em(cota, min(q, s.agora()), a["moeda"]) for q in (v[0], v[0] + segundos)]
				if None in dias:
					continue
				menor, maior = min(dias), max(dias)
			saida.append((v[0], v[2] * menor, v[3] * maior))
		return saida

	# ---- Aviso ----

	def _falar(self):
		"""Tudo o que disparou junto sai numa mensagem so."""
		agora, pausa, falhas = self._falas, self._falas_pausa, self._falhas
		self._falas, self._falas_pausa, self._falhas = [], [], []
		partes = []
		if len(pausa) == 1:
			partes.append(_("While the alerts were not running, {texto}").format(texto=pausa[0]))
		elif pausa:
			partes.append(_("While the alerts were not running, {n} targets were reached.").format(n=len(pausa)))
			partes += pausa
		if agora:
			# Translators: start of the spoken notice. Example: "Alert: Bitcoin reached 46,010 dollars..."
			partes.append(_("Alert:") if len(agora) == 1 else _("{n} alerts:").format(n=len(agora)))
			partes += agora
		if partes:
			self._s.avisar_alerta(" ".join(partes + falhas))
		elif falhas:
			self._s.avisar(" ".join(falhas))


def quando_txt(d, agora=None):
	"""Horario de um disparo. O que veio de uma vela e aproximado; de vela de um dia, so a data."""
	agora = time.time() if agora is None else agora
	if d["precisao"] >= 1440:
		return _("around {data}").format(data=num.data(dt.datetime.fromtimestamp(d["quando"]).date()))
	hora = num.momento(d["quando"], agora)
	return _("around {hora}").format(hora=hora) if d["pausa"] else _("at {hora}").format(hora=hora)
