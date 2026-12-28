Sub CSV出力()
    Dim 保存先 As String
    保存先 = "C:\keiri\振込データ_" & Format(Date, "yyyymmdd") & ".csv"
    Sheets("振込").Copy
    Application.DisplayAlerts = False
    ActiveWorkbook.SaveAs Filename:=保存先, FileFormat:=xlCSV
    ActiveWorkbook.Close False
    Application.DisplayAlerts = True
    MsgBox "保存しました" & vbCrLf & 保存先
End Sub
