$ErrorActionPreference = 'Stop'
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$doc = $word.Documents.Open('E:\CUBEmx\project_package\rc522\.tmp_exp1\report.docx', $false, $true)
$doc.Repaginate()
$pages = $doc.ComputeStatistics(2)
$pdf = 'E:\CUBEmx\project_package\rc522\.tmp_exp1\report_preview.pdf'
$doc.ExportAsFixedFormat($pdf, 17)
$doc.Close(0)
$word.Quit()
Write-Output "pages=$pages"
