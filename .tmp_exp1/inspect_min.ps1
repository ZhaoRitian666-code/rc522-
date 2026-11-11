$ErrorActionPreference = 'Stop'
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$doc = $word.Documents.Open('E:\CUBEmx\project_package\rc522\.tmp_exp1\min_test.docx', $false, $true)
$doc.Repaginate()
Write-Output ("pages={0}" -f $doc.ComputeStatistics(2))
$tbl = $doc.Tables(2)
for ($r = 1; $r -le $tbl.Rows.Count; $r++) {
  $p = $tbl.Rows($r).Range.Paragraphs(1).Range
  Write-Output ("row {0}: page={1} text={2}" -f $r, $p.Information(3), $p.Text)
}
$doc.Close(0)
$word.Quit()
