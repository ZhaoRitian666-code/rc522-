$ErrorActionPreference = 'Stop'
$word = New-Object -ComObject Word.Application
$word.Visible = $false
foreach ($n in 4,5,6,7,8,9) {
  $path = "E:\CUBEmx\project_package\rc522\.tmp_exp1\min_$n.docx"
  $doc = $word.Documents.Open($path, $false, $true)
  $doc.Repaginate()
  $tbl = $doc.Tables(2)
  $r = $tbl.Rows(4).Range.Paragraphs(1).Range
  Write-Output ("n=$n pages={0} row4page={1}" -f $doc.ComputeStatistics(2), $r.Information(3))
  $doc.Close(0)
}
$word.Quit()
