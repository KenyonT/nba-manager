"""Dados estáticos da liga: as 30 franquias e nomes para geração de jogadores."""

# (sigla, cidade, nome, conferência, divisão)
TEAMS = [
    ("BOS", "Boston", "Celtics", "Leste", "Atlântico"),
    ("BKN", "Brooklyn", "Nets", "Leste", "Atlântico"),
    ("NYK", "New York", "Knicks", "Leste", "Atlântico"),
    ("PHI", "Philadelphia", "76ers", "Leste", "Atlântico"),
    ("TOR", "Toronto", "Raptors", "Leste", "Atlântico"),
    ("CHI", "Chicago", "Bulls", "Leste", "Central"),
    ("CLE", "Cleveland", "Cavaliers", "Leste", "Central"),
    ("DET", "Detroit", "Pistons", "Leste", "Central"),
    ("IND", "Indiana", "Pacers", "Leste", "Central"),
    ("MIL", "Milwaukee", "Bucks", "Leste", "Central"),
    ("ATL", "Atlanta", "Hawks", "Leste", "Sudeste"),
    ("CHA", "Charlotte", "Hornets", "Leste", "Sudeste"),
    ("MIA", "Miami", "Heat", "Leste", "Sudeste"),
    ("ORL", "Orlando", "Magic", "Leste", "Sudeste"),
    ("WAS", "Washington", "Wizards", "Leste", "Sudeste"),
    ("DEN", "Denver", "Nuggets", "Oeste", "Noroeste"),
    ("MIN", "Minnesota", "Timberwolves", "Oeste", "Noroeste"),
    ("OKC", "Oklahoma City", "Thunder", "Oeste", "Noroeste"),
    ("POR", "Portland", "Trail Blazers", "Oeste", "Noroeste"),
    ("UTA", "Utah", "Jazz", "Oeste", "Noroeste"),
    ("GSW", "Golden State", "Warriors", "Oeste", "Pacífico"),
    ("LAC", "LA", "Clippers", "Oeste", "Pacífico"),
    ("LAL", "Los Angeles", "Lakers", "Oeste", "Pacífico"),
    ("PHX", "Phoenix", "Suns", "Oeste", "Pacífico"),
    ("SAC", "Sacramento", "Kings", "Oeste", "Pacífico"),
    ("DAL", "Dallas", "Mavericks", "Oeste", "Sudoeste"),
    ("HOU", "Houston", "Rockets", "Oeste", "Sudoeste"),
    ("MEM", "Memphis", "Grizzlies", "Oeste", "Sudoeste"),
    ("NOP", "New Orleans", "Pelicans", "Oeste", "Sudoeste"),
    ("SAS", "San Antonio", "Spurs", "Oeste", "Sudoeste"),
]

# Nomes para jogadores gerados (calouros do draft e agentes livres), por origem
NAME_POOLS = {
    "eua": (
        ["James", "Marcus", "Tyler", "Jalen", "Devin", "Andre", "Malik", "Darius", "Isaiah", "Kevin",
         "Jordan", "Trey", "Cameron", "Brandon", "Josh", "Aaron", "Derrick", "Terrence", "Jamal", "Keegan",
         "Zion", "Amen", "Scoot", "DeAndre", "Tre", "Jaylen", "Keyonte", "Cason", "Bronny", "Dariq",
         "Kobe", "Jabari", "Jaden", "Ausar", "Kel'el", "Reed", "Bryce", "Tyrese", "Coby", "Shaedon",
         "Kendall", "Quentin", "Desmond", "Rayan", "Ace", "Dylan", "Cody", "Marquis", "Elijah", "Xavier",
         "Javon", "Tariq", "Caleb", "Micah", "Nolan", "Gradey", "Walker", "Reggie", "Collin", "Hunter"],
        ["Johnson", "Williams", "Brown", "Jones", "Davis", "Miller", "Wilson", "Moore", "Taylor", "Thomas",
         "Jackson", "White", "Harris", "Martin", "Thompson", "Robinson", "Walker", "Young", "Allen", "King",
         "Carter", "Mitchell", "Turner", "Phillips", "Campbell", "Parker", "Evans", "Edwards", "Collins", "Reed",
         "Washington", "Freeman", "Brooks", "Bridges", "Holiday", "Sheppard", "Castle", "Fears", "Whitmore", "Barnes",
         "McCain", "Hampton", "Dickinson", "Bassey", "Kessler", "Ware", "Lively", "Thornton", "Grimes", "Coleman",
         "Gaines", "Mays", "Howard", "Pullin", "Sims", "Boone", "Frazier", "Haynes", "Stokes", "Vance"]),
    "europa": (
        ["Nikola", "Luka", "Bogdan", "Dario", "Tomas", "Nikolas", "Matas", "Rokas", "Vasilije", "Aleksej",
         "Mario", "Moussa", "Bilal", "Zaccharie", "Tidjane", "Ousmane", "Nolan", "Rudy", "Franz", "Moritz",
         "Dennis", "Daniel", "Lauri", "Kristaps", "Arturs", "Jonas", "Domantas", "Ivan", "Hugo", "Juan",
         "Santi", "Usman", "Alperen", "Cedi", "Furkan", "Goga", "Sandro", "Vlatko", "Dalibor", "Filip"],
        ["Petrovic", "Bogdanovic", "Jokic", "Micic", "Novak", "Sabonis", "Valanciunas", "Jovic", "Pokusevski", "Hezonja",
         "Diabate", "Coulibaly", "Salaun", "Risacher", "Sarr", "Fournier", "Wagner", "Schroder", "Theis", "Markkanen",
         "Porzingis", "Zagars", "Kurucs", "Garuba", "Aldama", "Hernangomez", "Abrines", "Sengun", "Osman", "Korkmaz",
         "Bitadze", "Mamukelashvili", "Cancar", "Kalinic", "Bertans", "Krejci", "Vesely", "Satoransky", "Dragic", "Tomic"]),
    "africa": (
        ["Moses", "Victor", "Ibou", "Precious", "Khaman", "Christian", "Mouhamed", "Babacar", "Joel", "Pascal",
         "Serge", "Bismack", "Oumar", "Mamadi", "Josh", "Chuma", "Ochai", "Ade", "Emmanuel", "Kofi"],
        ["Diallo", "Okafor", "Mensah", "Badji", "Achiuwa", "Maluach", "Koloko", "Gueye", "Ndiaye", "Embiid",
         "Siakam", "Ibaka", "Biyombo", "Okogie", "Agbaji", "Okoro", "Murray-Boyles", "Ogunbowale", "Boateng", "Mbaye"]),
    "latina": (
        ["Bruno", "Gabriel", "Felipe", "Mateus", "Rafael", "Lucas", "Didi", "Leandro", "Raulzinho", "Yago",
         "Facundo", "Luis", "Carlos", "Jose", "Gui", "Marcelinho", "Nene", "Anderson", "Vitor", "Thiago"],
        ["Silva", "Santos", "Oliveira", "Fernandez", "Caboclo", "Louzada", "Barbosa", "Neto", "Varejao", "Campazzo",
         "Deck", "Scola", "Ginobili", "Nocioni", "Garcia", "Benite", "Huertas", "Faverani", "Lima", "Souza"]),
    "asia_oceania": (
        ["Josh", "Dyson", "Jock", "Patty", "Rui", "Yuta", "Zhou", "Hao", "Kai", "Lachlan",
         "Joe", "Matisse", "Will", "Xavier", "Duop", "Mitch", "Taran", "Alex", "Yudai", "Steven"],
        ["Giddey", "Daniels", "Landale", "Mills", "Hachimura", "Watanabe", "Qi", "Yang", "Sotto", "Olbrich",
         "Ingles", "Thybulle", "Magnay", "Cooks", "Reath", "Creek", "Armstrong", "Ducas", "Baba", "Adams"]),
}
NAME_POOL_WEIGHTS = {"eua": 0.62, "europa": 0.18, "africa": 0.08, "latina": 0.07, "asia_oceania": 0.05}

# Regras da liga fictícia
SALARY_CAP = 140.6       # milhões
LUXURY_TAX = 170.8
ROSTER_MAX = 15
ROSTER_MIN = 13

# Regras do modo "elencos reais" (temporada 2026-27, valores aproximados)
REAL_SALARY_CAP = 165.0
REAL_LUXURY_TAX = 201.0
REAL_ROSTER_MAX = 20     # 15 contratos padrão + two-way e lesionados listados pela liga
