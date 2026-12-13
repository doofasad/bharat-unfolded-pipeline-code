"""Mirror queue.json to a private Notion child, one mobile-width progress bar per episode."""
import datetime
import os
import re
import sys

import episode_state as state
import notion_sync as notion

TITLE = 'Bharat Unfolded timeline'
HELP = 'All times IST. Filled: complete. Ring: current. Empty: ahead. ? means an old completion time was not recorded.'
LABELS = ('PROP', 'WRITE', 'REVIEW', 'VOICE', 'BUILD', 'POST')
WIDTHS = (5, 6, 7, 6, 5, 5)


def clock(value):
    if not value:
        return ''
    if len(value) == 10:
        return value[5:]
    return datetime.datetime.fromisoformat(value).astimezone(state.IST).strftime('%H:%M')


def bar(row):
    times = row.get('stages', {})
    # Later legacy timestamps do not prove the missing completion times of earlier stages.
    current = max((i for i, k in enumerate(state.STAGES) if times.get(k)), default=-1) + 1
    if row['status'] == 'posted':
        current = len(state.STAGES)
    steps = []
    for i, key in enumerate(state.STAGES):
        marker = ('■' if times.get(key) else
                  ('!' if row['status'] == 'blocked' else '◉') if i == current else
                  '?' if i < current else '□')
        steps.append(marker)
    text = '─'.join(s.center(w) for s, w in zip(steps, WIDTHS)) + '\n'
    text += ' '.join(s.center(w) for s, w in zip(LABELS, WIDTHS)) + '\n'
    text += ' '.join(clock(times.get(s)).center(w) for s, w in zip(state.STAGES, WIDTHS))
    if row['status'] == 'blocked':
        text += '\nBlocked: ' + row.get('reason', 'Reason not recorded')
    return text.rstrip()


def rep(block):
    kind = block['type']
    return block[kind]


def container(row):
    slug = row['dir'].split('/')[-1]
    title = (row.get('title') or slug).split('|')[0].strip()
    return notion.heading(f'{slug} · {title}', 3), notion.code(bar(row))


def sync(rows):
    if not notion.KEY or not notion.PAGE:
        raise ValueError('Notion integration missing')
    siblings = notion.children(notion.PAGE)
    matching = [b for b in siblings if b['type'] == 'child_page' and rep(b).get('title') == TITLE]
    if len(matching) > 1:
        raise ValueError('multiple timeline pages; will not choose one silently')
    if matching:
        page = matching[0]['id']
    else:
        page = notion.api('POST', 'pages', {'parent': {'page_id': notion.PAGE},
                          'properties': {'title': {'type': 'title', 'title': [{'type': 'text', 'text': {'content': TITLE}}]}},
                          'children': [notion.para(HELP)]})['id']
    blocks = notion.children(page)
    current = {}
    for i, b in enumerate(blocks[:-1]):
        if b['type'] == 'heading_3' and blocks[i+1]['type'] == 'code':
            slug = notion.rich_text(b).split(' · ', 1)[0]
            if re.fullmatch(r'[a-zA-Z0-9-]+', slug):
                current[slug] = (b, blocks[i+1])
    for row in rows:
        slug = row['dir'].split('/')[-1]
        heading, code = container(row)
        if slug not in current:
            notion.append(page, [heading, code])
            continue
        for new, old in zip((heading, code), current[slug]):
            text = rep(new)['rich_text'][0]['text']['content']
            if text != notion.rich_text(old):
                notion.api('PATCH', 'blocks/' + old['id'], {new['type']: rep(new)})
    print(notion.api('GET', 'pages/' + page)['url'])


if __name__ == '__main__':
    rows = state.read()['episodes']
    if '--dry-run' in sys.argv:
        for row in rows:
            print(row['dir'] + '\n' + bar(row))
    elif os.environ.get('TIMELINE_MODE') == 'notion-text':
        sync(rows)
    else:
        print('Dashboard awaiting layout choice; no Notion changes made.')
