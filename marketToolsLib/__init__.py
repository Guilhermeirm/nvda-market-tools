# -*- coding: utf-8 -*-
# Modulos de apoio do Market Tools. Ficam fora de globalPlugins de proposito:
# la dentro so pode haver o arquivo de entrada, marketTools.py.
#
# rede      internet: baixar JSON, tipos de erro, ritmo e filas em segundo plano
# fontes    Kraken, CoinGecko, Frankfurter e Banco Central (nao conhecem as telas)
# calculos  variacoes, conversao e resumo por dia (so contas)
# numeros   numeros, precos e datas no formato do idioma
# moedas    nomes das moedas e conferencia entre CoinGecko e Kraken
# periodos  variacoes de 1 hora a 1 ano, medias moveis e historicos longos
# informacoes  quais informacoes aparecem nas listas e em que ordem
# alertas   alertas de preco: verificacao, pausas e historico
# carteira  carteira de treino, com dinheiro ficticio
# dados     o que fica gravado em disco
# servico   junta tudo: o que pedir, quando, e o que ja se sabe
# linhas    o texto de cada linha e de cada informacao
# exportar  o historico da Kraken em arquivo CSV
# textos    "O que e isto?"
# telas     janelas
# painel    Preferencias do NVDA
VERSAO = "1.0.0"
