# The animated demo in the README. Regenerate with:
#   pixi run train && vhs docs/demo.tape && tmux -L fhe-demo kill-server
Output docs/demo.gif

Set Shell "bash"
Set FontSize 14
Set Width 1560
Set Height 640
Set Padding 14
Set Theme "Catppuccin Mocha"
Set TypingSpeed 45ms
Set Framerate 10

Hide
Type "bash docs/demo-panes.sh"
Enter
Sleep 4s
Type "clear"
Enter
Show

Sleep 1s
Type "pixi run -q client -- --prefix ka --count 3"
Sleep 400ms
Enter
Sleep 32s
