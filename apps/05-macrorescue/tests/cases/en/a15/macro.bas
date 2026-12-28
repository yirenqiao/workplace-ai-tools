Sub PettyCash()
' numbers the vouchers + running balance    D Pugh 11/2003
Dim n As Integer, bal As Currency
bal = Range("F3")
n = 6
again:
If Cells(n, 3) = "" And Cells(n, 4) = "" And Cells(n, 5) = "" Then GoTo finish
If Cells(n, 2) = "" Then Cells(n, 2) = "PC" & Format(n - 5, "000")
bal = bal + Cells(n, 4) - Cells(n, 5)
Cells(n, 6) = bal
n = n + 1
GoTo again
finish:
Cells(n + 1, 3) = "Balance c/f"
Cells(n + 1, 6) = bal
Range(Cells(n + 1, 3), Cells(n + 1, 6)).Font.Bold = True
Cells(n + 2, 3) = "Top up needed"
Cells(n + 2, 6) = 100 - bal
If bal < 20 Then MsgBox "Only " & Format(bal, "0.00") & " left in the tin!"
End Sub
