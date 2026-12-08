# 🏀 NBA Manager

Simulador de gerência (GM) de basquete no estilo NBA, feito em Python puro, jogado no terminal.
Você assume uma das 30 franquias e cuida do elenco, dos titulares, das contratações, das trocas
e do draft, temporada após temporada.

> **Elencos reais 2026-27:** os 30 elencos atuais da NBA (cerca de 530 jogadores, com salários e anos de
> contrato), importados da API pública da ESPN. As notas de cada jogador são calculadas a partir das
> estatísticas reais das últimas 3 temporadas. Também existe o modo **liga fictícia**, com jogadores gerados.
>
> Para atualizar os elencos (trocas, contratações): `python3 scripts/fetch_real_rosters.py`

## Como jogar

### 🌍 Online

**https://kenyont.github.io/nba-manager/**: abre direto no navegador, sem instalar nada.
O motor Python roda no próprio navegador (via [Pyodide](https://pyodide.org)) e o jogo
fica salvo no navegador (localStorage).

### 🌐 No navegador, rodando local (servidor Flask)

```bash
pip install flask
python3 -m nba_manager.web            # abre em http://127.0.0.1:5000
```

O site tem painel do time, elenco com escolha de titulares, jogos com box score,
classificação, líderes, mercado de agentes livres, central de trocas e chave dos playoffs.
O jogo é salvo automaticamente em `save.pkl` (use `--save outro.pkl` para mudar).

### 💻 No terminal

```bash
python3 -m nba_manager                 # nova liga, escolhe o time
python3 -m nba_manager --team BOS      # já começa com o Boston
python3 -m nba_manager --ficticio     # liga com jogadores gerados
python3 -m nba_manager --seed 42       # liga reproduzível
python3 -m nba_manager --load save.pkl # continua um jogo salvo
```

Ou instale como comando: `pip install -e .` e rode `nba-manager`.

## Funcionalidades

- **30 franquias** em 2 conferências e 6 divisões, com elencos de 13 a 15 jogadores.
- **Jogadores** com 7 atributos (3PT, meia distância, garrafão, passe, rebote, defesa, físico),
  overall por posição, potencial, idade e contrato.
- **Motor de jogo posse a posse**: escolha de arremesso pelos atributos, defesa adversária,
  turnovers, roubos, tocos, faltas e lances livres, rebotes ofensivos, assistências,
  mando de quadra e prorrogação. Gera box score completo.
- **Temporada de 82 jogos**, classificação por conferência, líderes estatísticos e lesões.
- **Playoffs**: top 8 de cada conferência, séries melhor de 7 (2-2-1-1-1).
- **Mercado**: agentes livres, dispensas, trocas com IA que avalia valor e salário
  (teto salarial e luxury tax).
- **Offseason**: evolução e declínio por idade, aposentadorias, fim de contratos e renovações,
  draft de 2 rodadas na ordem inversa da classificação.
- **Save/load** do jogo.

## Estrutura

```
nba_manager/
  models.py     # Player, Team, Contract
  data.py       # franquias, nomes, regras salariais
  real_rosters.json  # elencos reais (gerado pelo script de importação)
  generator.py  # geração de liga, agentes livres e classes de draft
  engine.py     # simulação de partidas
  league.py     # calendário, classificação, playoffs, mercado, offseason
  cli.py        # interface de terminal
  web/
    api.py      # API do jogo (usada pelo Flask e pelo navegador)
    app.py      # servidor Flask local
    static/     # página (HTML, CSS, JS)
scripts/
  fetch_real_rosters.py # importa elencos reais e calcula as notas
  build_site.py # gera a versão estática (_site/) para o GitHub Pages
.github/workflows/pages.yml  # testa e publica o site a cada push na main
tests/          # pytest
```

## Testes

```bash
pip install pytest flask
python3 -m pytest
```

## Ideias para próximas versões

- Play-in, escolhas de draft negociáveis e scouting
- Táticas (ritmo, foco em 3 pontos, defesa em zona) e minutos manuais
- Química, moral e negociação de contratos
- Prêmios (MVP, Calouro do Ano) e histórico de temporadas
- Vários saves e exportar/importar save

## Dados do Basketball-Reference (opcional, só local)

A página de cada jogador pode mostrar os dados completos do
[Basketball-Reference](https://www.basketball-reference.com) (foto, mão de arremesso,
ensino médio, parentes, All-Star, estatísticas avançadas reais, séries de playoff,
carreiras parecidas, contrato e salários). Esses dados **não** vão para o GitHub
nem para o site público: ficam num arquivo na sua máquina.

```bash
python3 scripts/fetch_bbref.py
```

O script espera alguns segundos entre cada página (o site bloqueia quem passa de
~20 acessos por minuto), então leva uns 35 minutos. Ele guarda tudo em cache em
`.bbref_cache/`: se for interrompido, é só rodar de novo. Depois, jogue pela
versão local:

```bash
python3 -m nba_manager.web.app
```
