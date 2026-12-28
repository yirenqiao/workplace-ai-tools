Option Explicit
' Match the bank receipts to the open sales invoices
'   1st go - invoice number is in the bank details and the amount agrees  (green)
'   2nd go - exactly one open invoice with that amount                    (orange, please check)
'   the rest goes on the Unmatched sheet
' Priya S., accounts, May 2017

Private Type BankLine
    SheetRow As Long
    BankDate As Date
    Details As String
    Amount As Currency
    Done As Boolean
End Type

Dim arrBank() As BankLine
Dim nBank As Long
Dim varInv As Variant           ' invoices in memory: no, customer, date, amount, paid on, how

Sub MatchReceipts()
    Dim i As Long, k As Long
    Dim hits1 As Long, hits2 As Long

    LoadBank
    If nBank = 0 Then
        MsgBox "No receipts to match.", vbExclamation
        Exit Sub
    End If
    With Worksheets("Invoices")
        varInv = .Range("A2:F" & .Cells(.Rows.Count, 1).End(xlUp).Row).Value
    End With

    For i = 1 To nBank
        For k = 1 To UBound(varInv, 1)
            If IsOpen(k) And InStr(1, arrBank(i).Details, CStr(varInv(k, 1))) > 0 Then
                If CCur(varInv(k, 4)) = arrBank(i).Amount Then
                    MarkPaid i, k, "Inv no", RGB(198, 239, 206)
                    hits1 = hits1 + 1
                    Exit For
                End If
            End If
        Next k
    Next i

    For i = 1 To nBank
        If Not arrBank(i).Done Then
            k = OnlyOneWithAmount(arrBank(i).Amount)
            If k > 0 Then
                MarkPaid i, k, "Amount", RGB(255, 192, 0)
                hits2 = hits2 + 1
            End If
        End If
    Next i

    ListUnmatched
    MsgBox hits1 & " matched on invoice number, " & hits2 & " on amount, " & _
           nBank - hits1 - hits2 & " left over.", vbInformation, "Bank receipts"
End Sub

Private Sub LoadBank()
    Dim ws As Worksheet
    Dim r As Long

    Set ws = Worksheets("Bank")
    nBank = 0
    ReDim arrBank(1 To ws.Cells(ws.Rows.Count, 1).End(xlUp).Row)
    For r = 2 To UBound(arrBank)
        ' only money in, and not the ones done last time
        If ws.Cells(r, 4).Value > 0 And ws.Cells(r, 6).Value = "" Then
            nBank = nBank + 1
            arrBank(nBank).SheetRow = r
            arrBank(nBank).BankDate = ws.Cells(r, 1).Value
            arrBank(nBank).Details = UCase(ws.Cells(r, 3).Value)
            arrBank(nBank).Amount = ws.Cells(r, 4).Value
        End If
    Next r
End Sub

Private Function IsOpen(k As Long) As Boolean
    IsOpen = (varInv(k, 1) <> "" And varInv(k, 5) = "")
End Function

' row in varInv, 0 = none, -1 = more than one
Private Function OnlyOneWithAmount(curAmt As Currency) As Long
    Dim k As Long
    For k = 1 To UBound(varInv, 1)
        If IsOpen(k) Then
            If CCur(varInv(k, 4)) = curAmt Then
                If OnlyOneWithAmount <> 0 Then
                    OnlyOneWithAmount = -1
                    Exit Function
                End If
                OnlyOneWithAmount = k
            End If
        End If
    Next k
End Function

Private Sub MarkPaid(i As Long, k As Long, strHow As String, lngColour As Long)
    varInv(k, 5) = arrBank(i).BankDate
    With Worksheets("Invoices")
        .Cells(k + 1, 5).Value = arrBank(i).BankDate
        .Cells(k + 1, 6).Value = strHow
        .Range(.Cells(k + 1, 1), .Cells(k + 1, 6)).Interior.Color = lngColour
    End With
    With Worksheets("Bank").Cells(arrBank(i).SheetRow, 6)
        .Value = varInv(k, 1)
        .Interior.Color = lngColour
    End With
    arrBank(i).Done = True
End Sub

Private Sub ListUnmatched()
    Dim ws As Worksheet
    Dim i As Long, r As Long

    Set ws = Worksheets("Unmatched")
    ws.Range("A5:D500").ClearContents
    ws.Range("A2").Value = "Run on " & Format(Now, "ddd d mmm yyyy")
    r = 5
    For i = 1 To nBank
        If Not arrBank(i).Done Then
            ws.Cells(r, 1).Value = arrBank(i).BankDate
            ws.Cells(r, 2).Value = arrBank(i).Details
            ws.Cells(r, 3).Value = arrBank(i).Amount
            Select Case OnlyOneWithAmount(arrBank(i).Amount)
                Case -1: ws.Cells(r, 4).Value = "more than one invoice with this amount"
                Case Else: ws.Cells(r, 4).Value = "ask customer"
            End Select
            r = r + 1
        End If
    Next i
    ws.Range("C4").Value = Application.WorksheetFunction.Sum(ws.Range("C5:C500"))
    ws.Range("C4:C500").NumberFormat = "#,##0.00"
End Sub
