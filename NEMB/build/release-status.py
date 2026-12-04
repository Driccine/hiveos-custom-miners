#!/usr/bin/env python3
"""Avoid rebuilding or replacing an already published version."""
import json
import os
import sys
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen


def main():
    tag = sys.argv[1]
    repository = os.environ['GITHUB_REPOSITORY']
    headers = {'Accept': 'application/vnd.github+json', 'User-Agent': 'NEMB-release-check'}
    if os.environ.get('GH_TOKEN'):
        headers['Authorization'] = 'Bearer ' + os.environ['GH_TOKEN']
    url = 'https://api.github.com/repos/' + repository + '/releases/tags/' + quote(tag, safe='')
    try:
        with urlopen(Request(url, headers=headers), timeout=30) as response:
            release = json.load(response)
    except HTTPError as error:
        if error.code != 404:
            raise
        needed = True
    else:
        if release.get('draft'):
            raise SystemExit('A draft already exists for this version; inspect it before publishing.')
        needed = False
    with open(os.environ['GITHUB_OUTPUT'], 'a', encoding='utf-8') as output:
        output.write('needed=' + str(needed).lower() + '\n')
    print('Version available for publication.' if needed else
          'Version already published. Existing assets preserved; increment the version for another release.')


if __name__ == '__main__':
    main()
