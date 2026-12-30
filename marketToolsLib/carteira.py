# -*- coding: utf-8 -*-
# Carteira de treino: dinheiro ficticio, comprado e vendido por precos reais e pequenos da
# Kraken. Roda na thread principal, como o servico: aqui nada espera a internet.
#
# So moedas com par confirmado na Kraken: o preco da CoinGecko nao pode ir para o disco, e
# a carteira precisa guardar o que foi comprado. O preco de agora nunca fica salvo: e sempre
# pedido de novo, como nos alertas.

import addonHandler
addonHandler.initTranslation()

from decimal import Decimal, InvalidOperation

from . import fontes as fon
from . import moedas
from . import numeros as num

LIMITE = 90  # segundos de folga, alem do intervalo, para um preco contar como de agora


# ---- Disco -------------------------------------------------------------------

def para_disco(c):
	if c is None:
		return None
	return {"moeda": c["moeda"], "saldo": str(c["saldo"]), "posicoes": {id_moeda: {
		"item": p["item"], "quantidade": str(p["quantidade"]), "custo": str(p["custo"]), "quando": p["quando"]}
		for id_moeda, p in c["posicoes"].items()}}


def do_disco(d):
	"""A carteira salva, ou None se ainda nao foi criada ou estiver estragada."""
	if not isinstance(d, dict):
		return None
	try:
		moeda, saldo = str(d["moeda"]), Decimal(d["saldo"])
		if moeda not in moedas.MOEDAS_PADRAO or saldo < 0:
			return None
		posicoes = {}
		for id_moeda, p in (d.get("posicoes") or {}).items():
			item = p.get("item")
			if not isinstance(item, dict) or any(not isinstance(item.get(k), str) for k in ("tipo", "id", "sigla", "nome")):
				continue
			quantidade, custo = Decimal(p["quantidade"]), Decimal(p["custo"])
			if quantidade <= 0 or custo < 0:
				continue
			posicoes[id_moeda] = {"item": {k: item[k] for k in ("tipo", "id", "sigla", "nome")},
				"quantidade": quantidade, "custo": custo, "quando": float(p["quando"])}
		return {"moeda": moeda, "saldo": saldo, "posicoes": posicoes}
	except (KeyError, TypeError, ValueError, InvalidOperation, AttributeError):
		return None


# ---- O motor -----------------------------------------------------------------

class Carteira:
	def __init__(self, servico):
		self._s = servico
		self.em_operacao = None  # par da Kraken em compra ou venda, para o preco seguir vivo

	@property
	def _c(self):
		return self._s.dados.carteira

	def criada(self):
		return self._c is not None

	def moeda_diferente(self):
		"""A carteira foi criada numa moeda padrao diferente da atual."""
		c = self._c
		return c is not None and c["moeda"] != self._s.moeda

	def saldo(self):
		return self._c["saldo"]

	def posicoes(self):
		"""[(id_moeda, posicao)], da compra mais recente a mais antiga."""
		return sorted(self._c["posicoes"].items(), key=lambda kv: -kv[1]["quando"])

	def posicao(self, id_moeda):
		"""A posicao daquela moeda, ou None se nao tiver mais."""
		return self._c["posicoes"].get(id_moeda) if self._c else None

	def criar(self, saldo):
		self._s.dados.carteira = {"moeda": self._s.moeda, "saldo": saldo, "posicoes": {}}
		self._s.dados.gravar()
		self._s.avisar_tela()

	def recomecar(self, saldo):
		self.criar(saldo)

	def motivo_sem_operar(self, item=None):
		"""Por que nao da pra comprar ou vender agora, ou "" se da."""
		if self._c is None:
			return _("Create the wallet first, with an initial balance.")
		if self.moeda_diferente():
			return _("This wallet was created in another currency. Change the default currency back, in the NVDA "
				"settings, Market Tools category, or start over.")
		if item is not None and (item["tipo"] != "cripto" or not self._s.pares_de(item)):
			return _("{nome} cannot be bought. This only works with coins that have a verified pair on "
				"Kraken.").format(nome=moedas.nome_falavel(item["nome"], item["sigla"], item["id"]))
		return ""

	def pedidos(self):
		"""Pares da Kraken que a carteira precisa agora: a moeda em compra ou venda, ou, com a
		aba Carteira aberta, todas as posicoes, para mostrar o valor de agora."""
		s = self._s
		if self.em_operacao:
			pares = [self.em_operacao]
		elif self._c is not None and not self.moeda_diferente() and s.aba == "carteira":
			pares = [p for p in (s.par(pos["item"]) for _id, pos in self.posicoes()) if p]
		else:
			pares = []
		saida = {p[2] for p in pares}
		if any(s.cambio_kraken(p[0]) for p in pares):
			saida.add(fon.Kraken.EURUSD[0])
		return saida

	def _preco(self, item, campo):
		s = self._s
		par = s.par(item)
		if not par:
			return None
		t = s.ticker.get(par[1])
		if not t or s.agora() - t["inicio"] > LIMITE + s.dados.intervalo:
			return None
		f = s.fator_agora(par[0])
		return t[campo] * f[0] if f else None

	def preco_compra(self, item):
		"""O que a pessoa pagaria para comprar agora, ou None."""
		return self._preco(item, "venda")

	def preco_venda(self, item):
		"""O que a pessoa receberia vendendo agora, ou None."""
		return self._preco(item, "compra")

	def valor_posicao(self, id_moeda):
		"""Quanto se receberia vendendo tudo dessa posicao agora, ou None."""
		p = self._c["posicoes"].get(id_moeda)
		if not p:
			return None
		preco = self.preco_venda(p["item"])
		return preco * p["quantidade"] if preco is not None else None

	def comprar(self, item, gastar, taxa):
		"""(motivo, resultado). resultado: {quantidade, preco, total}, se comprou; motivo e ""
		nesse caso, ou o porque de nao ter comprado."""
		motivo = self.motivo_sem_operar(item)
		if motivo:
			return motivo, None
		if not gastar or gastar <= 0:
			return _("Type a value greater than zero, for example 100 or 12.50."), None
		c = self._c
		if gastar > c["saldo"]:
			return _("You do not have {saldo} in your balance.").format(saldo=num.preco(c["saldo"], c["moeda"])), None
		preco = self.preco_compra(item)
		if preco is None:
			return _("I do not have the current Kraken price yet. Try again in a few seconds."), None
		quantidade = gastar * (1 - taxa) / preco
		c["saldo"] -= gastar
		p = c["posicoes"].get(item["id"])
		if p:
			p["quantidade"] += quantidade
			p["custo"] += gastar
		else:
			c["posicoes"][item["id"]] = {"item": {k: item[k] for k in ("tipo", "id", "sigla", "nome")},
				"quantidade": quantidade, "custo": gastar, "quando": self._s.agora()}
		self._s.dados.gravar()
		self._s.avisar_tela()
		return "", {"quantidade": quantidade, "preco": preco, "total": gastar}

	def vender(self, id_moeda, quantidade, taxa):
		"""(motivo, resultado). `quantidade` None vende tudo da posicao. resultado: {quantidade,
		preco, total, ganho}, se vendeu."""
		motivo = self.motivo_sem_operar()
		if motivo:
			return motivo, None
		c = self._c
		p = c["posicoes"].get(id_moeda)
		if not p:
			return _("You do not have this coin in your wallet anymore."), None
		if quantidade is None:
			quantidade = p["quantidade"]
		elif not quantidade or quantidade <= 0 or quantidade > p["quantidade"]:
			return _("Type a quantity greater than zero, up to how much you have, {quantidade} {sigla}.").format(
				quantidade=num.razao(p["quantidade"]), sigla=p["item"]["sigla"]), None
		preco = self.preco_venda(p["item"])
		if preco is None:
			return _("I do not have the current Kraken price yet. Try again in a few seconds."), None
		total = quantidade * preco * (1 - taxa)
		custo = p["custo"] * (quantidade / p["quantidade"])
		p["quantidade"] -= quantidade
		p["custo"] -= custo
		if p["quantidade"] <= 0:
			del c["posicoes"][id_moeda]
		c["saldo"] += total
		self._s.dados.gravar()
		self._s.avisar_tela()
		return "", {"quantidade": quantidade, "preco": preco, "total": total, "ganho": total - custo}
