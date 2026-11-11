$ErrorActionPreference = 'Stop'
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$doc = $word.Documents.Open('E:\CUBEmx\project_package\rc522\.tmp_exp1\report.docx', $false, $true)
$doc.Repaginate()
for ($t = 1; $t -le $doc.Tables.Count; $t++) {
  $tbl = $doc.Tables($t)
  Write-Output ("table {0}: rows={1} startPage={2}" -f $t, $tbl.Rows.Count, $tbl.Range.Information(3))
  if ($t -eq 2) {
    for ($r = 1; $r -le $tbl.Rows.Count; $r++) {
      $p = $tbl.Rows($r).Range.Paragraphs(1).Range
      Write-Output ("  row {0}: page={1} text={2}" -f $r, $p.Information(3), $p.Text.Substring(0, [Math]::Min(20, $p.Text.Length)))
    }
  }
}
$doc.Close(0)
$word.Quit()
