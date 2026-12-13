"""Approved posting entry point. All uploads use the durable YouTube ledger."""
import os
import sys

import post_youtube

if os.environ.get('CONFIRM_POST') != 'yes':
    sys.exit('FAIL: post gate not confirmed (CONFIRM_POST=yes)')
try:
    sys.exit(post_youtube.main())
except Exception as exc:
    sys.exit('FAIL: ' + str(exc))
