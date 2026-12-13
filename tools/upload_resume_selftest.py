#!/usr/bin/env python3
"""Offline fixture for partial YouTube 308 acknowledgements. No requests leave the process."""
import io
import tempfile
import urllib.error
from pathlib import Path
from unittest.mock import patch

import post_youtube as writer


class Response:
    def __init__(self, status, headers=None):
        self.status, self.headers = status, headers or {}
        self.file = io.BytesIO(b'{"id":"fixture_only"}')

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.file.close()

    def read(self):
        return self.file.read()


def run(path, answers, expected, success):
    observed = []
    def fake_open(req, timeout):
        observed.append((req.get_header("Content-range"), req.data))
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer
    with patch.object(writer, 'CHUNK', 4), patch.object(writer.time, 'sleep'), \
         patch.object(writer.urllib.request, 'urlopen', side_effect=fake_open):
        try:
            result = writer.upload('https://example.invalid/fixture', path, tries=3)
        except RuntimeError:
            assert not success
        else:
            assert success and result['id'] == 'fixture_only'
    assert observed == expected, (observed, expected)


with tempfile.TemporaryDirectory() as d:
    path = Path(d) / 'fixture.mp4'
    path.write_bytes(b'ABCDEFGH')
    run(path, [Response(308, {'Range': 'bytes=0-1'}),
               urllib.error.HTTPError('https://example.invalid', 308, '', {'Range': 'bytes=0-5'}, None),
               Response(201)],
        [('bytes 0-3/8', b'ABCD'), ('bytes 2-5/8', b'CDEF'), ('bytes 6-7/8', b'GH')], True)
    run(path, [Response(308)] * 3, [('bytes 0-3/8', b'ABCD')] * 3, False)
    run(path, [Response(308, {'Range': 'bytes=0-6'})], [('bytes 0-3/8', b'ABCD')], False)
print('PASS: partial 308 in both response paths, no Range stays at same offset, impossible Range fails closed')
