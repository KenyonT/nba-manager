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

FIRST_NAMES = [
    "James", "Marcus", "Tyler", "Jalen", "Devin", "Andre", "Malik", "Chris", "Darius", "Isaiah",
    "Kevin", "Jordan", "Trey", "Cameron", "Brandon", "Lucas", "Mateus", "Rafael", "Nikola", "Luka",
    "Giannis", "Victor", "Pascal", "Josh", "Aaron", "Derrick", "Terrence", "Jamal", "Keegan", "Evan",
    "Bruno", "Gabriel", "Felipe", "Tomas", "Dario", "Omar", "Kofi", "Zion", "Amen", "Scoot",
]

LAST_NAMES = [
    "Johnson", "Williams", "Brown", "Jones", "Davis", "Miller", "Wilson", "Moore", "Taylor", "Thomas",
    "Jackson", "White", "Harris", "Martin", "Thompson", "Robinson", "Walker", "Young", "Allen", "King",
    "Silva", "Santos", "Oliveira", "Petrovic", "Doncic", "Okafor", "Mensah", "Diallo", "Fernandez", "Novak",
    "Carter", "Mitchell", "Turner", "Phillips", "Campbell", "Parker", "Evans", "Edwards", "Collins", "Reed",
]

SALARY_CAP = 140.6       # milhões
LUXURY_TAX = 170.8
ROSTER_MAX = 15
ROSTER_MIN = 13
