# -*- coding: utf-8 -*-
# O que fica em disco: favoritos, alertas, preferencias e os ultimos precos da Kraken e da
# Frankfurter. Nada da CoinGecko: os termos dela exigem criptografia.
#
# Fica num arquivo proprio, e nao no nvda.ini, por dois motivos: o NVDA copia o
# nvda.ini inteiro para o registro no modo de depuracao, e a chave da CoinGecko nao
# pode aparecer la; e perfis de configuracao mudariam a moeda padrao sem querer.

import json
import os
from decimal import Decimal, InvalidOperation

from . import alertas as ale
from . import carteira as car
from . import informacoes as inf
from .moedas import MOEDAS_PADRAO
from .rede import log

INTERVALO_PADRAO, INTERVALO_MIN, INTERVALO_MAX = 30, 10, 600
# Variacao minima, em %, para falar sozinho o preco da moeda em foco.
MINIMAS = tuple(map(Decimal, ("0.1", "0.2", "0.5", "1", "2", "5")))
MINIMA_PADRAO = Decimal("0.5")


class Dados:
	def __init__(self, caminho, pode_gravar=lambda: True):
		self.caminho, self._pode_gravar = caminho, pode_gravar
		self.moeda = ""        # vazio: ainda nao foi escolhida
		self.intervalo = INTERVALO_PADRAO
		self.chave = ""
		self.falar_foco = False
		self.minima = MINIMA_PADRAO
		self.som = False       # som curto quando um alerta dispara
		self.informacoes = inf.padrao()  # [[codigo, aparece]], na ordem das listas
		self.alertas = []      # ver alertas.py
		self.disparos = []     # os 100 ultimos, do mais novo para o mais antigo
		self.favoritos = []    # [{"tipo": "cripto"|"moeda", "id", "sigla", "nome", "kraken"?}]
		self.precos = {}       # {id: {"valor", "moeda", "momento"}} so da Kraken
		self.taxas = {}        # {moeda: (taxa, data)} da Frankfurter
		self.carteira = None   # ver carteira.py; None ate a pessoa criar
		self._ler()

	def _ler(self):
		try:
			with open(self.caminho, encoding="utf-8") as f:
				d = json.load(f)
			if not isinstance(d, dict):
				raise ValueError("formato inesperado")
		except FileNotFoundError:
			return
		except (OSError, ValueError) as e:
			# So o tipo do erro: o conteudo do arquivo pode ter a chave.
			log.warning("Market Tools: could not read the saved data (%s); keeping a copy", type(e).__name__)
			try:
				os.replace(self.caminho, self.caminho + ".com_erro")
			except OSError:
				pass
			return
		if d.get("moeda") in MOEDAS_PADRAO:
			self.moeda = d["moeda"]
		if isinstance(d.get("intervalo"), int):
			self.intervalo = min(INTERVALO_MAX, max(INTERVALO_MIN, d["intervalo"]))
		if isinstance(d.get("chave"), str):
			self.chave = d["chave"]
		self.falar_foco = d.get("falar_foco") is True
		self.som = d.get("som") is True
		self.informacoes = inf.normalizar(d.get("informacoes"))
		# Um arquivo da 0.1 nao tem estas listas: comecam vazias, e o resto fica como esta.
		self.alertas = ale.alertas_do_disco(d.get("alertas") or [])
		self.disparos = ale.disparos_do_disco(d.get("disparos") or [])
		self.minima = next((m for m in MINIMAS if str(m) == d.get("minima")), MINIMA_PADRAO)
		for f in d.get("favoritos") or []:
			if isinstance(f, dict) and f.get("tipo") in ("cripto", "moeda") and all(
					isinstance(f.get(k), str) for k in ("id", "sigla", "nome")):
				self.favoritos.append(f)
		try:
			self.precos = {k: {"valor": Decimal(v["valor"]), "moeda": v["moeda"], "momento": float(v["momento"])}
				for k, v in (d.get("precos") or {}).items()}
			self.taxas = {k: (Decimal(v[0]), str(v[1])) for k, v in (d.get("taxas") or {}).items()}
		except (InvalidOperation, KeyError, TypeError, ValueError, AttributeError):
			self.precos, self.taxas = {}, {}
		self.carteira = car.do_disco(d.get("carteira"))

	def gravar(self):
		"""Grava de uma vez so: uma queda de energia nao deixa o arquivo pela metade."""
		if not self._pode_gravar():
			return False
		ids = {f["id"] for f in self.favoritos}
		d = {"moeda": self.moeda, "intervalo": self.intervalo, "chave": self.chave,
			"falar_foco": self.falar_foco, "minima": str(self.minima), "som": self.som, "informacoes": self.informacoes,
			"favoritos": self.favoritos,
			"alertas": ale.para_disco(self.alertas), "disparos": ale.para_disco(self.disparos),
			"precos": {k: dict(v, valor=str(v["valor"])) for k, v in self.precos.items() if k in ids},
			"taxas": {k: [str(v[0]), v[1]] for k, v in self.taxas.items()},
			"carteira": car.para_disco(self.carteira)}
		try:
			os.makedirs(os.path.dirname(self.caminho), exist_ok=True)
			with open(self.caminho + ".tmp", "w", encoding="utf-8") as f:
				json.dump(d, f, ensure_ascii=False, indent=1)
			os.replace(self.caminho + ".tmp", self.caminho)
			return True
		except OSError:
			log.warning("Market Tools: could not save the data", exc_info=True)
			return False
