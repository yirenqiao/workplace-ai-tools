Option Explicit

' 店舗から届いた日報（nippo_*.xls*）をまとめて取り込む
' 取り込んだファイルは「済」フォルダへ移す

Private Const GYO_KAISHI As Long = 6
Private wsT As Worksheet
Private folder As String

Sub 日報一括取込()
    Dim fso As Object, f As Object
    Dim fName As String
    Dim files() As String
    Dim n As Long, i As Long, gyo As Long

    Set wsT = ThisWorkbook.Worksheets("取込")
    folder = wsT.Range("B2").Value
    If Right(folder, 1) <> "\" Then folder = folder & "\"

    Set fso = CreateObject("Scripting.FileSystemObject")
    If Not fso.FolderExists(folder) Then
        wsT.Range("B3").Value = "フォルダがありません"
        Exit Sub
    End If
    If Not fso.FolderExists(folder & "済") Then fso.CreateFolder folder & "済"

    '先に一覧を作る（Dirの途中でファイルを動かさない）
    fName = Dir(folder & "nippo_*.xls*")
    Do While fName <> ""
        n = n + 1
        ReDim Preserve files(1 To n)
        files(n) = fName
        fName = Dir()
    Loop
    If n = 0 Then Exit Sub

    Application.ScreenUpdating = False
    Application.DisplayAlerts = False
    gyo = wsT.Cells(wsT.Rows.Count, 1).End(xlUp).Row + 1
    If gyo < GYO_KAISHI Then gyo = GYO_KAISHI

    For i = 1 To n
        wsT.Cells(gyo, 1).Value = files(i)
        If 日報読込(folder & files(i), gyo) Then
            wsT.Cells(gyo, 6).Value = "OK"
            If fso.FileExists(folder & "済\" & files(i)) Then fso.DeleteFile folder & "済\" & files(i)
            fso.MoveFile folder & files(i), folder & "済\" & files(i)
            累計加算 wsT.Cells(gyo, 2).Value, wsT.Cells(gyo, 4).Value
        Else
            wsT.Cells(gyo, 6).Value = "NG"
            wsT.Cells(gyo, 6).Interior.ColorIndex = 3
        End If
        gyo = gyo + 1
    Next i

    wsT.Range("B3").Value = Now
    Application.DisplayAlerts = True
    Application.ScreenUpdating = True
    ThisWorkbook.Save
End Sub

Private Function 日報読込(ByVal path As String, ByVal gyo As Long) As Boolean
    Dim wb As Workbook
    日報読込 = False
    On Error Resume Next
    Set wb = Workbooks.Open(path, UpdateLinks:=0, ReadOnly:=True)
    On Error GoTo 0
    If wb Is Nothing Then Exit Function
    With wb.Worksheets(1)
        wsT.Cells(gyo, 2).Value = .Range("B1").Value
        wsT.Cells(gyo, 3).Value = .Range("B2").Value
        wsT.Cells(gyo, 4).Value = .Range("B5").Value
        wsT.Cells(gyo, 5).Value = .Range("B6").Value
        日報読込 = (.Range("B1").Value <> "" And IsNumeric(.Range("B5").Value))
    End With
    wb.Close False
End Function

Private Sub 累計加算(ByVal tenpo As String, ByVal uriage As Double)
    Dim c As Range
    With ThisWorkbook.Worksheets("累計")
        Set c = .Columns(1).Find(What:=tenpo, LookAt:=xlWhole)
        If c Is Nothing Then
            Set c = .Cells(.Rows.Count, 1).End(xlUp).Offset(1, 0)
            c.Value = tenpo
        End If
        c.Offset(0, 1).Value = c.Offset(0, 1).Value + uriage
        c.Offset(0, 2).Value = c.Offset(0, 2).Value + 1
    End With
End Sub
