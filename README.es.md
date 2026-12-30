# Market Tools para NVDA

[English](README.md) | [Português](README.pt-BR.md)

Precios de criptomonedas y divisas desde el teclado, para quienes usan el lector de pantalla [NVDA](https://www.nvaccess.org/).

Versión 1.0.0, la primera estable.

**El complemento solo informa.** No es asesoramiento financiero, no compra ni vende, los precios pueden tener errores o retrasos, y no hay garantía. Lee los términos completos en el manual del complemento o en el botón "Fuentes y avisos".

## Qué hace

- Favoritos, las 100 mayores criptomonedas y búsqueda en todas las monedas de CoinGecko.
- Una línea corta por moneda: nombre, precio y variación en 24 horas. La flecha derecha dice el resto de la información, una por vez.
- Tú eliges qué información aparece y en qué orden: variaciones de 1 hora a 1 año, medias móviles, máximo, mínimo, volumen, capitalización y otras.
- Historial de 7 días, 30 días, 90 días, 1 año, 2 años, 5 años y todo el historial disponible en Kraken. El historial de Kraken se puede guardar en CSV, para uso personal.
- "¿Y si hubiera comprado?" y "Simular compras mensuales": simulaciones con los precios reales pasados de una moneda y una comisión ajustable. No son predicciones.
- Cartera de entrenamiento: compra y venta de monedas con el precio real de Kraken y dinero ficticio, para practicar sin riesgo.
- Alertas de precio por valor o por porcentaje. Funcionan con la ventana cerrada, siempre que NVDA esté abierto y el ordenador, despierto.
- Comparación entre dos monedas.
- Divisas con conversor, y el valor oficial del real brasileño.
- "¿Qué es esto?": explicaciones cortas, en palabras sencillas.
- Español, portugués de Brasil e inglés.

## Cómo instalarlo

Necesitas NVDA 2024.1 o posterior. La última versión probada es la 2026.3.1.

1. Abre la página [Releases](https://github.com/Guilhermeirm/nvda-market-tools/releases) y descarga el archivo que termina en `.nvda-addon`.
2. Pulsa Intro en el archivo y confirma la instalación.
3. Reinicia NVDA cuando lo pida.
4. Pulsa NVDA+Alt+P. La primera vez, elige la moneda predeterminada.

## Órdenes

- NVDA+Alt+P: abre Market Tools. También está en el menú de NVDA, en Herramientas.
- NVDA+Alt+F: verbaliza los favoritos sin abrir nada.
- Verbalizar las alertas activas: sin tecla predeterminada. Elige una en el menú de NVDA, Preferencias, Gestos de entrada, categoría Market Tools.

Dentro de la ventana:

- Flechas arriba y abajo: cambian de moneda.
- Flechas derecha e izquierda: otra información de la misma moneda.
- Espacio: dice el valor de este momento, con la fuente y la hora.
- Intro: acciones, como añadir a favoritos, crear una alerta, ver el historial, comparar y copiar.
- Control+C: copia la línea actual con toda su información.
- Control+Tab: cambia de pestaña.
- F5: actualiza ahora.
- Escape: cierra.

El manual completo viene con el complemento: en la tienda de complementos de NVDA, en Complementos instalados, elige Ayuda.

## Fuentes

- Powered by [CoinGecko](https://www.coingecko.com): la lista de monedas, la búsqueda y las monedas que Kraken no tiene.
- Market Data: Kraken. Precios, alertas e historial.
- [Frankfurter](https://frankfurter.dev): cambio de referencia del día.
- Banco Central de Brasil, PTAX, licencia ODbL: valor oficial del real.

Ninguna de estas fuentes creó, patrocina ni respalda este complemento, y ninguna responde por decisiones tomadas con los datos.

## Privacidad

- El complemento no tiene servidor, cuenta ni medición de uso. El autor no recibe ningún dato tuyo.
- Las opciones, los favoritos, las alertas, las 100 últimas que saltaron, la cartera de entrenamiento y los últimos precios de Kraken y Frankfurter se guardan en tu ordenador, en la carpeta `marketTools`, dentro de la configuración de NVDA. La clave opcional de CoinGecko también está ahí, sin cifrar.
- Un archivo CSV del historial solo se crea cuando pides exportarlo, en la carpeta que elijas.
- Las peticiones van directamente a las cuatro fuentes anteriores. Cada una ve tu dirección IP, el nombre y la versión del complemento, y lo que se le pidió. CoinGecko también recibe el texto que buscas en todas las monedas y tu clave, si usas una.
- Con la ventana cerrada, solo hay peticiones cuando usas el atajo de los favoritos o tienes alguna alerta activa.
- Quitar el complemento no borra la carpeta `marketTools`. Para borrarlo todo, elimínala con NVDA cerrado.

## Cómo informar de problemas

Abre una [issue](https://github.com/Guilhermeirm/nvda-market-tools/issues) en español, portugués o inglés, e indica:

1. Las versiones de NVDA, Windows y Market Tools.
2. Qué hiciste, paso a paso.
3. Qué oíste y qué esperabas.

Si ayuda, incluye las líneas del registro de NVDA que mencionan Market Tools. Revísalas antes: el registro puede contener tu nombre de usuario de Windows y cosas de otros programas. No envíes nunca tu clave de CoinGecko ni el archivo `dados.json`.

## Para desarrolladores

El proyecto usa solo la biblioteca estándar de Python. En la carpeta del proyecto:

- `py empacotar.py` crea el paquete `.nvda-addon`.
- `py idiomas.py` actualiza las traducciones.
- `py -m unittest discover -s tests` ejecuta las pruebas. Las de ventanas necesitan wxPython y se omiten sin él.

## Licencia

Copyright (C) 2026 Guilherme Ítalo. [GNU General Public License, versión 2](LICENSE), texto en inglés.
