Option Explicit
'=====================================================
' Monthly sales summary      M. Hale, sales office, 06/2009
' Sales lines -> Summary, one row per customer
' 02/2010  volume discount added
' 01/2011  VAT now 20%
'=====================================================
Const CUT_OFF As Integer = 25
Const FIRST_ROW As Long = 5
Dim intYear As Integer
Dim intMonth As Integer

Sub MonthlySummary()
    Dim ws As Worksheet, wsOut As Worksheet
    Dim dic As Object
    Dim i As Long, r As Long, lngLast As Long
    Dim strCode As String
    Dim curNet As Currency, curVat As Currency
    Dim curTotal As Currency

    Application.ScreenUpdating = False
    Set ws = Worksheets("Sales lines")
    Set wsOut = Worksheets("Summary")
    intYear = Year(wsOut.Range("B2").Value)
    intMonth = Month(wsOut.Range("B2").Value)

    wsOut.Range("A5:H200").ClearContents
    wsOut.Range("A5:H200").Interior.ColorIndex = xlNone
    Set dic = CreateObject("Scripting.Dictionary")

    lngLast = ws.Cells(ws.Rows.Count, 1).End(xlUp).Row
    For i = 2 To lngLast
        If InPeriod(ws.Cells(i, 1).Value) Then
            strCode = ws.Cells(i, 3).Value
            If Not dic.Exists(strCode) Then
                r = FIRST_ROW + dic.Count
                dic.Add strCode, r
                wsOut.Cells(r, 1).Value = strCode
                wsOut.Cells(r, 2).Value = ws.Cells(i, 4).Value
            End If
            r = dic(strCode)
            curNet = ws.Cells(i, 7).Value * ws.Cells(i, 8).Value
            If ws.Cells(i, 6).Value = "Returned goods" Then curNet = -curNet
            wsOut.Cells(r, 3).Value = wsOut.Cells(r, 3).Value + curNet
            wsOut.Cells(r, 4).Value = wsOut.Cells(r, 4).Value + LineDiscount(strCode, ws.Cells(i, 6).Value, ws.Cells(i, 7).Value, curNet)
        End If
    Next i

    For r = FIRST_ROW To FIRST_ROW + dic.Count - 1
        curNet = wsOut.Cells(r, 3).Value - wsOut.Cells(r, 4).Value
        curVat = Round(curNet * VatRate(wsOut.Range("B2").Value), 2)
        wsOut.Cells(r, 5).Value = curVat
        wsOut.Cells(r, 6).Value = curNet + curVat
        wsOut.Cells(r, 7).Value = Round(curNet * 0.025, 0)      'commission for the rep, whole pounds
        If curNet + curVat >= 2500 Then
            wsOut.Cells(r, 8).Value = "Credit check"
            wsOut.Cells(r, 8).Interior.Color = RGB(255, 230, 153)
        End If
        curTotal = curTotal + curNet + curVat
    Next r

    wsOut.Range("A5:H" & FIRST_ROW + dic.Count - 1).Sort Key1:=wsOut.Range("A5"), Order1:=xlAscending, Header:=xlNo
    r = FIRST_ROW + dic.Count
    wsOut.Cells(r, 2).Value = "Total"
    wsOut.Cells(r, 6).Value = curTotal
    wsOut.Range("C5:G" & r).NumberFormat = "£#,##0.00"
    Application.ScreenUpdating = True
    MsgBox MonthName(intMonth) & " is done: " & dic.Count & " customers"
End Sub

' the sales month closes on the 25th, later sales belong to the next month
Private Function InPeriod(varDate As Variant) As Boolean
    Dim dtFirst As Date, dtLast As Date
    dtFirst = DateSerial(intYear, intMonth - 1, CUT_OFF + 1)
    dtLast = DateSerial(intYear, intMonth, CUT_OFF)
    InPeriod = (varDate >= dtFirst And varDate <= dtLast)
End Function

Private Function LineDiscount(strCode As String, varProduct As Variant, varQty As Variant, curAmount As Currency) As Currency
    If varProduct = "Delivery" Then Exit Function
    If strCode = "C015" Then
        LineDiscount = Round(curAmount * 0.12, 2)
    ElseIf varQty >= 100 Then
        LineDiscount = Round(curAmount * 0.05, 2)
    End If
End Function

Private Function VatRate(dtDay As Date) As Double
    If dtDay < DateSerial(2011, 1, 4) Then
        VatRate = 0.175
    Else
        VatRate = 0.2
    End If
End Function
