# -*- coding: utf-8 -*-
# O historico como arquivo CSV, para uso da propria pessoa. So com dados da Kraken, que
# autorizou isto por e-mail; os precos da CoinGecko nunca vao para o disco.
# Aqui so se monta e grava o arquivo: a janela que pergunta onde salvar esta em telas.py.

import addonHandler
addonHandler.initTranslation()

import csv
import io
import re
from decimal import Context, Decimal

from . import linhas as lin
from . import numeros as num

CREDITO = "Market Data: Kraken"  # exigido pela Kraken; nao se traduz
# Sobra para qualquer preco, e tira os 28 algarismos que uma conversao deixa.
_ALGARISMOS = Context(prec=12)


def motivo_para_nao_exportar(historico):
	"""Por que este historico nao pode virar arquivo, ou "" se pode. None: ainda nao chegou."""
	if historico is None:
		return _("There is no history to export yet.")
	if historico["fonte"] != "Kraken":
		return _("Only the history that comes from Kraken can be exported.")
	return "" if historico["dias"] else _("There is no history to export in this period.")


def nome_do_arquivo(sigla, historico, moeda):
	"""Sugestao de nome, sem o que o Windows nao aceita: "BTC-EUR 30 dias.csv"."""
	nome = "%s-%s %s" % (sigla, moeda, lin.NOMES_DOS_PERIODOS[historico["periodo"]])
	return re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", nome) + ".csv"


def _numero(valor, decimal):
	if valor is None:
		return ""
	return format(_ALGARISMOS.plus(Decimal(valor)).normalize(), "f").replace(".", decimal)


def texto(nome, historico, moeda):
	"""O arquivo inteiro. Titulos na primeira linha, uma linha por dia, semana ou mes, na ordem
	da tela, e as observacoes no fim, para nao atrapalhar quem abre numa planilha.
	Onde a virgula separa os centavos, as colunas se separam com ponto e virgula, como o Excel
	espera nesses idiomas."""
	decimal = num.separador_decimal()
	saida = io.StringIO()
	folha = csv.writer(saida, delimiter=";" if decimal == "," else ",", lineterminator="\r\n")
	# Translators: column titles of the exported file
	titulos = (_("date"), _("open"), _("high"), _("low"), _("closing price"), _("volume on Kraken"))
	folha.writerow([t[:1].upper() + t[1:] for t in titulos])
	dias = historico["dias"]
	for d in dias:
		folha.writerow([d["dia"].isoformat()] + [_numero(d[c], decimal)
			for c in ("abertura", "maxima", "minima", "fechamento", "volume")])
	folha.writerow([])
	# Translators: a note in the exported file. {moeda} is a code such as EUR
	folha.writerow([_("History: {nome}").format(nome=nome)])
	folha.writerow([_("Values in {moeda}").format(moeda=moeda)])
	if dias[0].get("tipo", "dia") != "dia":
		folha.writerow([_("Each line covers a period that starts on its date")])
	if dias[0]["hoje"]:
		folha.writerow([_("The first line has not ended yet: its closing price is the latest price")])
	if historico["convertido"]:
		folha.writerow([_("Values converted with the exchange rate of each moment")])
		if moeda == "BRL":
			folha.writerow([_("Reference exchange rates: Frankfurter. https://frankfurter.dev")])
	folha.writerow([CREDITO])
	return saida.getvalue()


def gravar(caminho, conteudo):
	"""Grava em UTF-8 com a marca no comeco, para o Excel acertar os acentos. Pode dar OSError."""
	with open(caminho, "w", encoding="utf-8-sig", newline="") as f:
		f.write(conteudo)
