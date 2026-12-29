#!/usr/bin/env python3
"""Dump what macOS Accessibility can see in Claude / ChatGPT(Codex) apps.

Run this while an approval card is on screen, then paste the output back.
It only reads UI text and button names; it clicks nothing.

Usage: python3 ui_dump.py [Claude|ChatGPT]
"""
import subprocess
import sys

APPS = sys.argv[1:] or ["Claude", "ChatGPT"]

SCRIPT = '''
on dumpApp(appName)
    set out to "=== " & appName & " ===" & linefeed
    tell application "System Events"
        if not (exists process appName) then
            return out & "(not running)" & linefeed
        end if
        tell process appName
            repeat with w in windows
                set out to out & "-- window: " & (name of w) & linefeed
                try
                    repeat with b in buttons of w
                        set out to out & "  [button] " & (name of b) & linefeed
                    end repeat
                end try
                try
                    repeat with t in static texts of w
                        set v to value of t
                        if v is not missing value and v is not "" then
                            set out to out & "  [text] " & v & linefeed
                        end if
                    end repeat
                end try
                -- Electron apps often nest everything in groups/web areas.
                try
                    set elems to entire contents of w
                    set shown to 0
                    repeat with e in elems
                        if shown >= 200 then exit repeat
                        try
                            set r to role of e
                            if r is "AXButton" then
                                set out to out & "  [deep button] " & (name of e) & linefeed
                                set shown to shown + 1
                            else if r is "AXStaticText" then
                                set v to value of e
                                if v is not missing value and v is not "" then
                                    set out to out & "  [deep text] " & v & linefeed
                                    set shown to shown + 1
                                end if
                            end if
                        end try
                    end repeat
                end try
            end repeat
        end tell
    end tell
    return out
end dumpApp

set resultText to ""
repeat with a in {%s}
    set resultText to resultText & dumpApp(a) & linefeed
end repeat
return resultText
'''


def main():
    app_list = ", ".join('"%s"' % a for a in APPS)
    proc = subprocess.run(
        ["osascript", "-e", SCRIPT % app_list],
        capture_output=True, text=True, timeout=60,
    )
    print(proc.stdout)
    if proc.returncode != 0:
        print("osascript error:", proc.stderr.strip(), file=sys.stderr)


if __name__ == "__main__":
    main()
