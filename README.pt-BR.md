# Market Tools para NVDA

[English](README.md) | [Español](README.es.md)

Cotações de criptomoedas e moedas pelo teclado, para quem usa o leitor de tela [NVDA](https://www.nvaccess.org/).

Versão 1.0.0, a primeira estável.

**O complemento só informa.** Não é recomendação financeira, não compra nem vende, os preços podem ter erro ou atraso, e não há garantia. Leia os termos completos no manual do complemento ou no botão "Fontes e avisos".

## O que faz

- Favoritos, as 100 maiores criptomoedas e busca em todas as moedas da CoinGecko.
- Uma linha curta por moeda: nome, preço e variação em 24 horas. A seta para a direita fala as outras informações, uma por vez.
- Você escolhe quais informações aparecem e em que ordem: variações de 1 hora a 1 ano, médias móveis, máxima, mínima, volume, valor de mercado e outras.
- Histórico de 7 dias, 30 dias, 90 dias, 1 ano, 2 anos, 5 anos e todo o histórico disponível na Kraken. O histórico da Kraken pode ser salvo em CSV, para uso pessoal.
- "E se eu tivesse comprado?" e "Simular compras mensais": simulações com os preços reais do passado de uma moeda e uma taxa ajustável. Não são previsões.
- Carteira de treino: compra e venda de moedas com o preço real da Kraken e dinheiro fictício, para praticar sem risco.
- Alertas de preço por valor ou por porcentagem. Funcionam com a janela fechada, desde que o NVDA esteja aberto e o computador, acordado.
- Comparação entre duas moedas.
- Moedas comuns com conversor, e o valor oficial do real.
- "O que é isto?": explicações curtas, em palavras simples.
- Português do Brasil, espanhol e inglês.

## Como instalar

Você precisa do NVDA 2024.1 ou mais novo. A última versão testada é a 2026.3.1.

1. Abra a página [Releases](https://github.com/Guilhermeirm/nvda-market-tools/releases) e baixe o arquivo que termina em `.nvda-addon`.
2. Aperte Enter no arquivo e confirme a instalação.
3. Reinicie o NVDA quando ele pedir.
4. Aperte NVDA+Alt+P. Na primeira vez, escolha a moeda padrão.

## Comandos

- NVDA+Alt+P: abre o Market Tools. Ele também está no menu do NVDA, em Ferramentas.
- NVDA+Alt+F: fala os favoritos sem abrir nada.
- Falar os alertas ativos: sem tecla padrão. Escolha uma no menu do NVDA, Preferências, Definir comandos, categoria Market Tools.

Dentro da janela:

- Seta para cima e para baixo: troca de moeda.
- Seta para a direita e para a esquerda: outras informações da mesma moeda.
- Espaço: fala o valor deste momento, com fonte e horário.
- Enter: ações, como favoritar, criar alerta, ver histórico, comparar e copiar.
- Control+C: copia a linha atual com todas as informações.
- Control+Tab: troca de aba.
- F5: atualiza agora.
- Escape: fecha.

O manual completo vem com o complemento: na loja de complementos do NVDA, em Complementos instalados, escolha Ajuda.

## Fontes

- Powered by [CoinGecko](https://www.coingecko.com): a lista de moedas, a busca e as moedas que a Kraken não tem.
- Market Data: Kraken. Preços, alertas e histórico.
- [Frankfurter](https://frankfurter.dev): câmbio de referência do dia.
- Banco Central do Brasil, PTAX, licença ODbL: valor oficial do real.

Nenhuma dessas fontes criou, patrocina ou apoia este complemento, e nenhuma responde por decisões tomadas com os dados.

## Privacidade

- O complemento não tem servidor, conta nem medição de uso. O autor não recebe nenhum dado seu.
- As preferências, os favoritos, os alertas, os 100 últimos que dispararam, a carteira de treino e os últimos preços da Kraken e da Frankfurter ficam no seu computador, na pasta `marketTools`, dentro da configuração do NVDA. A chave opcional da CoinGecko também fica ali, sem criptografia.
- Um arquivo CSV do histórico só é criado quando você pede para exportar, na pasta que você escolher.
- Os pedidos vão direto para as quatro fontes acima. Cada uma vê o seu endereço IP, o nome e a versão do complemento, e o que foi pedido a ela. A CoinGecko também recebe o texto que você procura em todas as moedas e a sua chave, se você usar uma.
- Com a janela fechada, só há pedidos quando você usa o atalho dos favoritos ou tem algum alerta ativo.
- Remover o complemento não apaga a pasta `marketTools`. Para apagar tudo, exclua essa pasta com o NVDA fechado.

## Como relatar problemas

Abra uma [issue](https://github.com/Guilhermeirm/nvda-market-tools/issues) em português, espanhol ou inglês, e diga:

1. As versões do NVDA, do Windows e do Market Tools.
2. O que você fez, passo a passo.
3. O que você ouviu e o que esperava.

Se ajudar, inclua as linhas do log do NVDA que falam do Market Tools. Revise antes: o log pode ter o seu nome de usuário do Windows e coisas de outros programas. Nunca envie a sua chave da CoinGecko nem o arquivo `dados.json`.

## Para desenvolvedores

O projeto usa só a biblioteca padrão do Python. Na pasta do projeto:

- `py empacotar.py` cria o pacote `.nvda-addon`.
- `py idiomas.py` atualiza as traduções.
- `py -m unittest discover -s tests` roda os testes. Os de janela precisam do wxPython e são pulados sem ele.

## Licença

Copyright (C) 2026 Guilherme Ítalo. [GNU General Public License, versão 2](LICENSE), texto em inglês.
