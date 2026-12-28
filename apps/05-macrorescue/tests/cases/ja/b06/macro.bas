Sub insatu()
    Dim saigo As Long
    Sheets("請求一覧").Select
    saigo = Range("A1").End(xlDown).Row
    With ActiveSheet.PageSetup
        .PrintArea = "$A$1:$F$" & saigo
        .PrintTitleRows = "$1:$1"
        .Orientation = xlLandscape
        .Zoom = False
        .FitToPagesWide = 1
        .FitToPagesTall = False
        .CenterFooter = "&P / &N ページ"
        .RightHeader = Format(Date, "yyyy年m月d日") & " 現在"
    End With
    ActiveWindow.SelectedSheets.PrintOut Copies:=2, Collate:=True
    Sheets("メニュー").Select
End Sub
