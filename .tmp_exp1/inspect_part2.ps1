$ErrorActionPreference = 'Stop'
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$doc = $word.Documents.Open('E:\CUBEmx\project_package\rc522\.tmp_exp1\report.docx', $false, $true)
$doc.Repaginate()
$tbl = $doc.Tables(3)
$r = $tbl.Rows(1).Range.Paragraphs(1).Range
Write-Output ("part2 firstParaPage={0}" -f $r.Information(3))
$doc.Close(0)
$word.Quit()
