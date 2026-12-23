#!/usr/bin/env python3
"""Refuses a sensitive action when the platform is in jury mode.

The mode is read on the main branch, so a personal branch cannot change it.
A missing or invalid file means jury mode.
"""
import os
import re
import sys
import urllib.parse
import urllib.request


def parse_mode(text):
    found = re.findall(r"^mode:[ \t]*([a-z]+)[ \t]*(?:#.*)?$", text, re.MULTILINE)
    return "development" if found == ["development"] else "jury"


def fetch_config():
    query = urllib.parse.urlencode({
        "path": "/config/platform.yml",
        "versionDescriptor.versionType": "branch",
        "versionDescriptor.version": "main",
        "$format": "text",
        "api-version": "7.1",
    })
    url = (f"{os.environ['SYSTEM_COLLECTIONURI']}{os.environ['SYSTEM_TEAMPROJECTID']}"
           f"/_apis/git/repositories/{os.environ['BUILD_REPOSITORY_ID']}/items?{query}")
    request = urllib.request.Request(url, headers={
        "Authorization": f"Bearer {os.environ['SYSTEM_ACCESSTOKEN']}", "Accept": "text/plain"})
    with urllib.request.urlopen(request, timeout=20) as response:
        return response.read().decode()


def current_mode():
    try:
        return parse_mode(fetch_config())
    except (OSError, KeyError, ValueError) as error:
        print(f"Configuration not readable ({type(error).__name__} {getattr(error, 'code', '')}): jury mode")
        return "jury"


def main():
    mode = current_mode()
    print(f"MODE: {mode}")
    if mode != "development":
        print("##vso[task.logissue type=error]JURY_MODE: this action is refused")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
