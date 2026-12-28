Option Explicit
' 請求書作成　2015/04　経理課
' 雛形をコピーして1社ずつPDFにし、担当者へメールで送る
Const 保存先 As String = "\\fileserver\keiri\請求書\"
Const PASS As String = "keiri2015"

Sub 請求書作成()
    Dim マスタ As Worksheet, 雛形 As Worksheet, ws As Worksheet
    Dim i As Long, 件数 As Long
    Dim ファイル As String

    If MsgBox("請求書を作成して、メールで送ります。よろしいですか？", vbYesNo) = vbNo Then Exit Sub
    Set マスタ = Worksheets("得意先")
    Set 雛形 = Worksheets("雛形")
    Application.DisplayAlerts = False
    On Error Resume Next

    For i = 2 To 100
        If マスタ.Cells(i, 1).Value = "" Then Exit For
        If マスタ.Cells(i, 4).Value = 0 Then GoTo 次へ
        雛形.Copy After:=Worksheets(Worksheets.Count)
        Set ws = ActiveSheet
        ws.Unprotect PASS
        ws.Name = マスタ.Cells(i, 1).Value
        ws.Range("A3").Value = マスタ.Cells(i, 2).Value & " 御中"
        ws.Range("D3").Value = Date
        ws.Range("D10").Value = マスタ.Cells(i, 4).Value
        ws.Range("D11").Value = 支払期限(マスタ.Cells(i, 5).Value)
        ファイル = 保存先 & Format(Date, "yyyymm") & "_" & マスタ.Cells(i, 1).Value & ".pdf"
        ws.ExportAsFixedFormat Type:=xlTypePDF, Filename:=ファイル
        メール送信 マスタ.Cells(i, 3).Value, ファイル
        ws.Delete
        件数 = 件数 + 1
次へ:
    Next i
    Application.DisplayAlerts = True
    MsgBox 件数 & "件送りました。"
End Sub

' 支払サイト：0=翌月末、1=翌々月10日
Private Function 支払期限(区分 As Variant) As Date
    If 区分 = 1 Then
        支払期限 = DateSerial(Year(Date), Month(Date) + 2, 10)
    Else
        支払期限 = DateSerial(Year(Date), Month(Date) + 2, 0)
    End If
End Function

Private Sub メール送信(宛先 As String, 添付 As String)
    Dim ol As Object, m As Object
    Set ol = CreateObject("Outlook.Application")
    Set m = ol.CreateItem(0)
    m.To = 宛先
    m.Subject = "請求書のご送付"
    m.Attachments.Add 添付
    m.Send
End Sub
