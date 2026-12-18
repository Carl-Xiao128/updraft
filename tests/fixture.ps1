# A small window for live tests: a search field, Go, a password field, Send.
# Its title shows what happened, so a test can read the result.
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$f = New-Object Windows.Forms.Form
$f.Text = 'Updraft Fixture: ready'
$f.Size = New-Object Drawing.Size(520, 300)
$f.StartPosition = 'Manual'
$f.Location = New-Object Drawing.Point(200, 160)
$f.TopMost = $true
$s = New-Object Windows.Forms.TextBox
$s.AccessibleName = 'Search'; $s.Location = New-Object Drawing.Point(20, 20); $s.Width = 300
$go = New-Object Windows.Forms.Button
$go.Text = 'Go'; $go.Location = New-Object Drawing.Point(340, 18); $go.Width = 120
$p = New-Object Windows.Forms.TextBox
$p.AccessibleName = 'Secret'; $p.UseSystemPasswordChar = $true
$p.Location = New-Object Drawing.Point(20, 70); $p.Width = 300
$send = New-Object Windows.Forms.Button
$send.Text = 'Send'; $send.Location = New-Object Drawing.Point(340, 68); $send.Width = 120
$big = New-Object Windows.Forms.TextBox
$big.AccessibleName = 'Notes'; $big.Multiline = $true
$big.Location = New-Object Drawing.Point(20, 120); $big.Size = New-Object Drawing.Size(440, 110)
$go.Add_Click({ $f.Text = "Updraft Fixture: results for [$($s.Text)] pw=$($p.Text.Length) notes=[$($big.Text)]" })
$send.Add_Click({ $f.Text = 'Updraft Fixture: SENT' })
$f.AcceptButton = $go
$f.Controls.AddRange(@($s, $go, $p, $send, $big))
$f.Add_Shown({ $f.Activate(); $s.Focus() })
[Windows.Forms.Application]::Run($f)
