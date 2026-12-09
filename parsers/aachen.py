import datetime
import re
from urllib.parse import parse_qs, urlparse
from urllib.request import Request, urlopen

from bs4 import BeautifulSoup as parse

from pyopenmensa.feed import OpenMensaCanteen, buildLegend
from utils import Parser


# Since the website relaunch (end of November 2026) the Studierendenwerk Aachen
# shows one page per canteen and day: /essen/?msp_mensa=<canteen id>&msp_day=<YYYY-MM-DD>.
# For a day without a plan (weekend, holiday) the page silently shows another day,
# so every page is checked against the day tab marked as active.

PRICE_ROLES = {
    'msp-preis-student': 'student',
    'msp-preis-mitarbeiter': 'employee',
    'msp-preis-gast': 'other',
}

DIET_NOTES = {
    'msp-diet-vegan': 'vegan',
    'msp-diet-vegetarisch': 'vegetarisch',
    'msp-diet-olv': 'OLV',
    'msp-diet-fisch': 'Fisch',
    'msp-diet-gefluegel': 'Geflügel',
    'msp-diet-rind': 'Rind',
    'msp-diet-schwein': 'Schwein',
}


def parse_url(url, today=False):
    canteen = OpenMensaCanteen()
    # unwanted automatic notes extraction would be done in `OpenMensaCanteen.addMeal()`
    # if we used `LazyBuilder.setLegendData()`, so we bypass it using a custom attribute
    canteen.legend = None

    for day in days_to_parse(today):
        document = fetch(url, day)
        if shown_day(document) != day:  # no plan for this day
            continue
        if canteen.legend is None:
            canteen.legend = parse_legend(document)
        parse_day(canteen, day, document)

    return canteen.toXMLFeed()


def days_to_parse(today=False):
    """Today only, or all weekdays of the current and the next week."""
    now = datetime.date.today()
    if today:
        return [now]
    monday = now - datetime.timedelta(days=now.weekday())
    return [monday + datetime.timedelta(days=offset)
            for offset in list(range(5)) + list(range(7, 12))]


def fetch(url, day):
    request = Request('{}&msp_day={}'.format(url, day.isoformat()),
                      headers={'User-Agent': 'OpenMensa Parser (https://github.com/mswart/openmensa-parsers)'})
    return parse(urlopen(request).read(), 'lxml')


def shown_day(document):
    link = document.select_one('li.msp-tab--active a')
    if link is None:
        return None
    day = parse_qs(urlparse(link.get('href', '')).query).get('msp_day')
    try:
        return datetime.date.fromisoformat(day[0]) if day else None
    except ValueError:
        return None


def parse_legend(document):
    legend = document.find(attrs={'class': 'msp-legende'})
    if legend is None:
        return {}
    regex = r'\((?P<name>[\dA-Z]+)\)\s*(?P<value>[\w\s-]+)'
    return buildLegend(text=legend.text, regex=regex)


def parse_day(canteen, day, document):
    for meal in document.find_all('li', attrs={'class': 'msp-gericht'}):
        category, name, notes, prices = parse_meal(meal, canteen.legend)
        if category and name:
            canteen.addMeal(day, category, name, notes, prices=prices)

    # "Hauptbeilagen" and "Nebenbeilage" are listed separately below the meals
    for group in document.find_all(attrs={'class': 'msp-beilage-gruppe'}):
        label = group.find(attrs={'class': 'msp-beilage-label'})
        values = group.find(attrs={'class': 'msp-beilage-werte'})
        if label is None or values is None:
            continue
        name, notes = parse_description(values, canteen.legend)
        if name:
            canteen.addMeal(day, clean(label.text).rstrip(':'), name, notes)


def parse_meal(item, legend):
    description = item.find(attrs={'class': 'msp-gericht-name'})
    if description is None:
        return None, None, [], {}

    category_tag = description.find(attrs={'class': 'msp-gericht-kategorie'})
    category = clean(category_tag.extract().text).rstrip(':') if category_tag else None

    name, notes = parse_description(description, legend)

    side_dish = item.find(attrs={'class': 'msp-gericht-beilage'})
    if side_dish and clean(side_dish.text):
        notes.append(clean(side_dish.text))

    # vegan, vegetarian, meat type, ... are only given as CSS classes
    classes = item.get('class', [])
    notes += [note for css_class, note in DIET_NOTES.items() if css_class in classes]

    prices = {}
    for price in item.find_all(attrs={'class': 'msp-preis'}):
        role = next((PRICE_ROLES[c] for c in price.get('class', []) if c in PRICE_ROLES), None)
        if role and clean(price.text):
            prices[role] = clean(price.text)

    return category, name, notes, prices


def parse_description(container, legend):
    """Meal name without the additive/allergen codes (<sup class="msp-code">), which become notes."""
    codes = set()
    for sup in container.find_all('sup'):
        codes.update(code.strip() for code in sup.extract().text.split(','))
    name = clean(container.text).replace(' |', ' |')
    notes = [legend.get(code, code) for code in sorted(codes) if code]
    return name, notes


def clean(text):
    return re.sub(r'\s+', ' ', text).strip()


parser = Parser(
    'aachen',
    handler=parse_url,
    shared_prefix='https://www.studierendenwerk-aachen.de/essen/?msp_mensa=',
)

parser.define('academica', suffix='3366')
parser.define('ahorn', suffix='3363')
parser.define('templergraben', suffix='6138')
parser.define('bayernallee', suffix='3365')
parser.define('eups', suffix='3362')
parser.define('vita', suffix='3361')
parser.define('juelich', suffix='3364')
parser.define('kmac', suffix='3359')
parser.define('suedpark', suffix='3360')
