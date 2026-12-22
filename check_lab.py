"""Optional offline Chrome check for the static lab against in-memory SQLite."""
from contextlib import closing
from pathlib import Path

from playwright.sync_api import sync_playwright

from server import add_forecast, add_outcome, connect, scores


def verify(page):
    sliders = page.locator('input').all()
    outcomes = page.locator('select').all()
    assert len(sliders) == len(outcomes) == 6
    with closing(connect(':memory:')) as db:
        for i, (slider, outcome) in enumerate(zip(sliders, outcomes)):
            forecast = dict(question='Trial', probability=int(slider.input_value()) / 100,
                            model='test', evidence='fixture')
            identifier, _ = add_forecast(db, forecast, str(i))
            if outcome.input_value():
                add_outcome(db, identifier, dict(outcome=int(outcome.input_value()), source='fixture'))
        result = scores(db)
    actual = page.locator('#score').text_content()
    if result['resolved']:
        assert abs(float(actual) - result['brier']) <= .00005001
    else:
        assert actual == '—'
    assert page.locator('#count').text_content() == f"{result['resolved']} resolved · {result['pending']} pending"
    for index, entry in enumerate(result['bins']):
        cells = page.locator('#bins tr').nth(index).locator('td').all_text_contents()
        assert int(cells[0]) == entry['count']
        for text, key in zip(cells[1:], ('mean_probability', 'observed_rate')):
            if entry['count']:
                assert abs(float(text.rstrip('%')) - entry[key] * 100) <= .05001
            else:
                assert text == '—'
    assert page.evaluate('document.documentElement.scrollWidth === innerWidth')


def check(browser, width):
    page = browser.new_page(offline=True, viewport=dict(width=width, height=900), is_mobile=width < 600)
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    page.goto((Path(__file__).parent / 'docs/index.html').resolve().as_uri())
    assert page.evaluate('innerWidth') == width
    assert page.locator('#score').text_content() == '0.1700'
    verify(page)
    page.get_by_label('Trial 2 probability').press('End')
    page.get_by_label('Trial 2 outcome').select_option('0')
    page.get_by_label('Trial 1 probability').press('Home')
    page.get_by_label('Trial 6 outcome').select_option('1')
    verify(page)
    for select in page.locator('select').all():
        select.select_option('')
    verify(page)
    page.get_by_role('button', name='Reset trials').press('Enter')
    assert page.locator('#score').text_content() == '0.1700'
    verify(page)
    assert not errors, errors
    page.close()
    print(f'{width}px passed')


if __name__ == '__main__':
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel='chrome')
        try:
            for width in (320, 390, 1280):
                check(browser, width)
        finally:
            browser.close()
