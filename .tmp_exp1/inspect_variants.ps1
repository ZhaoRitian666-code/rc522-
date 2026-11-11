$ErrorActionPreference = 'Stop'
$word = New-Object -ComObject Word.Application
$word.Visible = $false
foreach ($tag in 'p0','p01','p1') {
  $path = "E:\CUBEmx\project_package\rc522\.tmp_exp1\min_8_$tag.docx"
  $doc = $word.Documents.Open($path, $false, $true)
  $doc.Repaginate()
  $tbl = $doc.Tables(2)
  $r = $tbl.Rows(4).Range.Paragraphs(1).Range
  Write-Output ("$tag pages={0} row4page={1}" -f $doc.ComputeStatistics(2), $r.Information(3))
  $doc.Close(0)
}
$word.Quit()
