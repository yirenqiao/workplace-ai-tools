Sub CoinAnalysis()
'Works out the notes and coin for the wages order to the bank
'B Hollis Nov 2004
'Feb 05 - no more fifties, bank charges extra for them
    Dim Deno(11)
    Deno(1) = 2000: Deno(2) = 1000: Deno(3) = 500
    Deno(4) = 200: Deno(5) = 100: Deno(6) = 50
    Deno(7) = 20: Deno(8) = 10: Deno(9) = 5
    Deno(10) = 2: Deno(11) = 1
    Sheets("Wages").Select
    Range("D6:N200").Select
    Selection.ClearContents
    r = 6
    Tot = 0
NextMan:
    If Cells(r, 1) = "" Then GoTo Totals
    If Not IsNumeric(Cells(r, 3)) Then GoTo Skip      'SICK, LEFT, BACS
    Pence = CLng(Cells(r, 3) * 100)
    Tot = Tot + Pence
    For i = 1 To 11
        HowMany = Pence \ Deno(i)
        If HowMany > 0 Then Cells(r, i + 3) = HowMany
        Pence = Pence - HowMany * Deno(i)
    Next i
    'agreed with the men - always a fiver in the packet, so split the tenner
    If Cells(r, 5) = 1 And Cells(r, 6) = "" Then
        Cells(r, 5) = ""
        Cells(r, 6) = 2
    End If
Skip:
    r = r + 1
    GoTo NextMan
Totals:
    Cells(r + 1, 2) = "Number wanted"
    Cells(r + 2, 2) = "Value"
    For i = 1 To 11
        Cells(r + 1, i + 3).FormulaR1C1 = "=SUM(R6C:R[-2]C)"
        Cells(r + 2, i + 3) = Cells(r + 1, i + 3) * Deno(i) / 100
        BankTot = BankTot + Cells(r + 2, i + 3)
    Next i
    Cells(r + 2, 3) = BankTot
    Range(Cells(r + 2, 3), Cells(r + 2, 14)).NumberFormat = "#,##0.00"
    Range(Cells(r + 1, 2), Cells(r + 2, 14)).Font.Bold = True
    Cells(r + 1, 2).Select
    If CLng(BankTot * 100) <> Tot Then
        MsgBox "DOES NOT AGREE - bank " & Format(BankTot, "Currency") & " wages " & Format(Tot / 100, "Currency"), vbCritical
    Else
        MsgBox "Agrees. Order from bank " & Format(BankTot, "Currency")
    End If
End Sub
