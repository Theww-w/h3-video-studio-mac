on hasOpenPanel()
    tell application "System Events" to tell process "Doubao"
        repeat with w in windows
            if exists sheet 1 of w then return true
            if exists button "打开" of w then return true
        end repeat
    end tell
    return false
end hasOpenPanel
on normalizedLines(valueText)
    set previousDelimiters to AppleScript's text item delimiters
    set AppleScript's text item delimiters to return
    set pieces to text items of valueText
    set AppleScript's text item delimiters to linefeed
    set resultText to pieces as text
    set AppleScript's text item delimiters to previousDelimiters
    return resultText
end normalizedLines
on realClick(helper, x, y)
    do shell script "/usr/bin/osascript -l JavaScript " & quoted form of helper & " " & x & " " & y
end realClick
-- This driver only prepares a visible draft. It never presses Send/Generate.
on run argv
    set imageFolder to item 1 of argv
    set promptFile to item 2 of argv
    set helper to item 3 of argv
    set pythonBinary to item 4 of argv
    set observer to item 5 of argv
    set targetSeconds to item 6 of argv
    set targetModel to item 7 of argv
    set promptText to read (POSIX file promptFile) as «class utf8»
    set oldClipboard to the clipboard
    try
        tell application "Doubao" to activate
        tell application "System Events"
            tell process "Doubao"
                set frontmost to true
                if my hasOpenPanel() then error "豆包存在文件弹窗，请先处理，未继续点击。"
                click menu item "新建对话" of menu 1 of menu bar item "文件" of menu bar 1
                delay 0.8
                set size of front window to {1200, 800}
                set position of front window to {100, 80}
                delay 0.4
                set p to position of front window
                set px to item 1 of p
                set py to item 2 of p
                my realClick(helper, 65, 150)
                delay 2.5
                -- The calibrated client layout: 1200x800 points with sidebar visible.
                do shell script quoted form of pythonBinary & " " & quoted form of observer & " --ensure"
                do shell script quoted form of pythonBinary & " " & quoted form of observer & " --configure " & targetSeconds & " " & quoted form of targetModel
                my realClick(helper, 323, 755)
                repeat 30 times
                    if my hasOpenPanel() then exit repeat
                    delay 0.1
                end repeat
                if not (my hasOpenPanel()) then error "未出现图片选择窗口，停止上传。"
                keystroke "g" using {command down, shift down}
                delay 0.3
                set the clipboard to imageFolder
                keystroke "v" using command down
                delay 0.2
                key code 36
                delay 0.7
                key code 124
                delay 0.2
                keystroke "a" using command down
                delay 0.2
                key code 36
                repeat 50 times
                    if not (my hasOpenPanel()) then exit repeat
                    delay 0.1
                end repeat
                if my hasOpenPanel() then error "图片选择窗口未关闭，停止填词。"
                delay 2
                -- Do not press Return after pasting: that would submit generation.
                my realClick(helper, 700, 712)
                set the clipboard to promptText
                keystroke "v" using command down
                delay 0.6
                keystroke "a" using command down
                keystroke "c" using command down
                delay 0.3
                if my normalizedLines(the clipboard as text) is not my normalizedLines(promptText) then error "豆包输入框文本与固定提示词不一致，未提交；请检查长度限制。"
                key code 124
            end tell
        end tell
        set the clipboard to oldClipboard
        return "已选择参考图并粘贴提示词；未点击发送，图片上传完成状态需目视核对。"
    on error messageText number errorNumber
        set the clipboard to oldClipboard
        error messageText number errorNumber
    end try
end run
