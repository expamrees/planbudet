import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from app.ingestion.additional_adapters import checked, observation
from app.normalization.parsing import ParseBlocked, clean, parse_schedule


class MikhailovskyAdapter:
    url = 'https://mikhailovsky.ru/afisha/performances/'
    additional_allowed_urls = ('https://mikhailovsky.ru/afisha/',)
    version = 'mikhailovsky-calendar-v1'
    month_path = r'/afisha/performances/(20\d{2})/(1[0-2]|[1-9])/'
    months = 'январь февраль март апрель май июнь июль август сентябрь октябрь ноябрь декабрь'.split()
    title = '.card__title-wrap h2 a[href]'
    date = '.card__date'

    def extra_urls(self, html):
        soup = BeautifulSoup(html, 'html.parser')
        return sorted({urljoin(self.url, a['href']) for a in soup.select('a.select__option[href]')
                       if re.fullmatch(self.month_path, a['href'])})

    def extract_page(self, html, url):
        from app.normalization.engine import relative_selector
        soup = BeautifulSoup(html, 'html.parser')
        items = []
        for card in soup.select('.afisha__list .card.js-card'):
            title = card.select_one(self.title)
            if not title or not re.fullmatch(r'/afisha/performances/detail/[0-9]+/', title['href']):
                continue
            schedule = self.schedule(soup, card, url)
            if not schedule:
                continue
            detail = urljoin(self.url, title['href'])
            scope = relative_selector(soup, card)
            item = observation(card,key=detail,base=self.url,scope=scope,title=self.title,schedule=self.date,
                               detail=detail,image=card.select_one('.card__img'))
            item.schedule_text = schedule
            item.locators['category_hint'] = 'theatre'
            items.append(item)
        return checked(items)

    def extract(self, html):
        return self.extract_page(html, self.url)

    def schedule(self, soup, card, url):
        day = card.select_one('.card__day')
        fields = card.select('.card__time > span')
        if day is None or len(fields) != 2:
            return None
        month = clean(fields[0].get_text()).lower()
        time = re.fullmatch(r'(\d{1,2}:\d{2}) (Пн|Вт|Ср|Чт|Пт|Сб|Вс)', clean(fields[1].get_text()))
        if month not in self.months or time is None or not day.get_text(strip=True).isdigit():
            return None
        number = self.months.index(month) + 1
        if url == self.url:
            links = [a for button in soup.select('footer button.js-footer-more[data-tippy-content]')
                     for a in BeautifulSoup(button['data-tippy-content'], 'html.parser').select('a[href]')]
            years = {m[1] for a in links
                     if (m := re.fullmatch(self.month_path, a['href'])) and int(m[2]) == number
                     and clean(a.get_text(' ', strip=True)) == 'Прошедшие спектакли'}
        else:
            match = re.fullmatch(self.month_path, url.removeprefix('https://mikhailovsky.ru'))
            years = {match[1]} if match and int(match[2]) == number else set()
        if len(years) != 1:
            return None
        value = f'{int(day.get_text(strip=True)):02}.{number:02}.{next(iter(years))} {time[1]}'
        weekday = 'Пн Вт Ср Чт Пт Сб Вс'.split().index(time[2])
        try:
            return value if parse_schedule(value)['starts_on'].weekday() == weekday else None
        except ParseBlocked:
            return None
