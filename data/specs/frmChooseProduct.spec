form frmChooseProduct  skin=sknSwFrmf5f6fbxdcab
  flex flxMain  layout=free w=100% h=100% cx=unset
    flex flxPage  layout=vertical w=100% h=preferred top=0dp left=0dp cx=unset autogrow=1
      flex flxPhoneBar  layout=free w=100% h=56dp top=0dp left=0dp visible=false b3.visible=true cx=unset
        label lblPhoneBar1  w=100% h=preferred text="Open an account" skin=sknSwLbl0b0c2416Bxf3b8 top=18dp left=0dp align=5
        image imgPhoneBar1  w=40dp h=40dp src=figb38f044016.png top=8dp left=20dp cx=unset cy=unset
        image imgPhoneBar2  w=40dp h=40dp src=figaaf1729c34.png top=8dp right=20dp cx=unset cy=unset
      flex flxAvenza  layout=free w=100% h=88dp top=0dp left=0% b3.layout=vertical b3.visible=false cx=unset
        flex flxAvenza2  layout=free w=34.1% h=32dp top=28dp left=120dp b2.h=68dp b3.left=16dp b3.top=22dp b3.w=95% b3.h=30dp b2.left=40dp cx=unset
          flex flxAvenza3  layout=horizontal w=23.6% h=32dp top=0dp left=0% cx=unset
            image imgIcon  w=32dp h=32dp src=figabc9b02f54.png top=0dp left=0dp b3.visible=false cx=unset cy=unset
            label lblAvenza  w=preferred h=preferred top=2dp left=10dp skin=sknSwLbl0b0c2422Bx3054 text=avenza
          flex flxPersonal  layout=horizontal w=65% h=18dp top=7dp right=0dp b2.visible=false cx=unset
            label lblPersonal  w=preferred h=preferred top=0dp left=0dp skin=sknSwLbl0b0c2415x14b5 text=Personal
            label lblBusiness  w=preferred h=preferred top=0dp left=36dp skin=sknSwLbl3b3e6015x36e0 text=Business
            label lblWealth  w=preferred h=preferred top=0dp left=36dp skin=sknSwLbl3b3e6015x36e0 text=Wealth
            label lblHelp  w=preferred h=preferred top=0dp left=36dp skin=sknSwLbl3b3e6015x36e0 text=Help
        flex flxEnAr  layout=horizontal w=390dp h=44dp top=22dp right=120dp b2.h=68dp b3.left=16dp b3.top=14dp b3.w=95% b2.right=0dp cx=unset
          flex flxEnAr2  layout=horizontal w=24.2% h=34dp top=5dp left=0dp skin=sknSwFlxffffffR17x1025 b2.left=103dp cx=unset
            image imgIcon2  w=15dp h=15dp src=fig2ee35cb6a6.png top=10dp left=13dp b3.visible=false cx=unset cy=unset
            label lblEnAr  w=preferred h=preferred top=9dp left=6dp skin=sknSwLbl0b0c2413Bxe118 text="EN / AR"
          button btnResumeApplication  w=181dp h=44dp top=0dp left=3.1% skin=sknSwBtnffffff15BR14xafa9 text="Resume application" b2.visible=false
          button btnSignIn  w=89dp h=44dp top=0dp left=3.1% skin=sknSwBtn0b0c2415BR14x4f4d text="Sign in"
        flex flxEnd  layout=vertical w=100% h=22dp top=0dp left=0dp visible=false b3.visible=true cx=unset
      flex flxBackHome  layout=vertical w=83.3% h=preferred top=0dp left=8.3% b2.h=1062dp b3.left=5% b3.w=92% b3.h=preferred b2.left=5.2% b2.w=89.6% b3.top=16dp cx=unset autogrow=1
        flex flxBackHome2  layout=horizontal w=100% h=17dp top=40dp left=0dp b2.top=22dp b3.visible=false cx=unset
          image imgIcon3  w=16dp h=16dp src=fig45df4c9a5b.png top=0dp left=0dp b3.visible=false cx=unset cy=unset
          label lblBackHome  w=preferred h=preferred top=0dp left=8dp skin=sknSwLbl6a6e8c14xeaf1 text="Back to home"
        flex flxWhatWouldYou  layout=horizontal w=100% h=preferred top=0dp left=0dp b2.layout=vertical b2.h=preferred b3.layout=vertical b3.h=preferred b2.w=100% cx=unset autogrow=1
          flex flxWhatWouldYou2  layout=vertical w=67% h=preferred top=20dp left=0dp b2.left=0dp b2.top=18dp b2.w=100% b2.h=preferred b3.left=0dp b3.top=0dp b3.w=100% b3.h=preferred cx=unset autogrow=1
            label lblWhatWouldYou  w=100% h=preferred top=0dp left=0dp skin=sknSwLbl0b0c2444Bx64fe text="What would you like to open today?" b2.w=51.7% b2.skin=sknSwLbl0b0c2438Bx5711 b3.w=100% b3.skin=sknSwLbl0b0c2428Bx4617
            label lblPickProductGet  w=preferred h=preferred top=8dp left=0dp skin=sknSwLbl6a6e8c17x310b text="Pick a product to get started. You can add more any time." b2.skin=sknSwLbl6a6e8c16x9438 b3.w=100% b3.skin=sknSwLbl6a6e8c15x0cec b3.text="Pick a product. You can add more any time." b2.top=14dp b3.top=12dp
          flex flxPanel  layout=horizontal w=31.7% h=56dp top=46dp left=1.4% skin=sknSwFlxffffffR16x92a0 b2.left=0dp b2.top=28dp b2.w=100% b3.left=0dp b3.top=25dp b3.w=97.5% b3.h=58dp cx=unset
            image imgIcon4  w=20dp h=20dp src=fige71b486979.png top=18dp left=17dp b2.top=17dp b3.top=15dp cx=unset cy=unset
            textbox tbxSearchAccountsDeposits  w=84.5% h=28dp top=17dp left=10dp skin=sknSwTbxffffff15xdf85 placeholder="Search accounts, deposits, loans" b2.top=16dp b3.top=14dp
        flex flxRecommendedForYou  layout=horizontal w=100% h=129dp top=36dp left=0dp skin=sknSwFlx0b0c24R28xedf4 b3.top=10dp b2.top=20dp b2.h=102dp b3.w=97.5% b3.h=90dp cx=unset
          image imgIcon5  w=60dp h=60dp src=figb23328d1d2.png top=34dp left=32dp b2.w=54dp b2.h=54dp b3.left=16dp b3.w=44dp b3.h=44dp b2.top=23dp b2.left=23dp b3.top=22dp cx=unset cy=unset
          flex flxRecommendedForYou2  layout=vertical w=72.4% h=preferred top=28dp left=24dp b2.h=83dp b3.h=83dp b2.left=18dp b2.top=27dp b3.top=15dp b3.left=14dp cx=unset autogrow=1
            label lblRecommendedForYou  w=preferred h=preferred top=0dp left=0dp skin=sknSwLbl7ce6ff12Bx1410 text="RECOMMENDED FOR YOU" b3.skin=sknSwLbl7ce6ff11Bxa068
            label lblPrimeSavings4  w=100% h=preferred top=6dp left=0dp skin=sknSwLblffffff24Bx5e15 text="Prime Savings · 4.20% p.a. and no fees for 12 months" b2.w=102.7% b2.skin=sknSwLblffffff19Bxe8de b3.w=100% b3.skin=sknSwLblffffff15Bx36b6 b2.top=7dp b3.top=5dp
            label lblOurMostRewarding  w=preferred h=preferred top=4dp left=0dp skin=sknSwLbla9accb15x942b text="Our most rewarding savings account, opened fully online in about 6 minutes." b2.w=100% b2.visible=false b3.w=100% b3.visible=false
          flex flxViewOffer  layout=horizontal w=15% h=56dp top=36dp left=0.3% skin=sknSwFlxffffffR18xe0c2 b2.h=83dp b2.visible=false b3.h=83dp b3.visible=false cx=unset
            label lblViewOffer  w=preferred h=preferred top=18dp left=38dp skin=sknSwLbl0b0c2416Bxf3b8 text="View offer"
            image imgIcon6  w=18dp h=18dp src=fig8424b7170f.png top=19dp left=7dp b2.visible=false cx=unset cy=unset
        flex flxSavingsAccount  layout=horizontal w=100% h=preferred top=0dp left=0dp b2.layout=vertical b2.h=preferred b3.layout=vertical b3.h=preferred b2.top=20dp b3.top=16dp cx=unset autogrow=1
          flex flxSavingsAccount2  layout=horizontal w=49.2% h=preferred top=24dp left=0dp b2.left=0dp b2.top=0dp b2.w=100% b3.left=0dp b3.top=0dp b3.w=100% cx=unset autogrow=1
            flex flxSavingsAccount3  layout=vertical w=48.3% h=250dp top=0dp left=0dp skin=sknSwFlxffffffR24x7e5a b2.h=230dp b3.h=179dp b2.w=49.1% b3.w=47.1% cx=unset
              image imgIcon7  w=52dp h=52dp src=figeb125f562f.png top=25dp left=25dp b3.left=16dp b3.w=44dp b3.h=37dp b2.top=24dp b3.top=16dp cx=unset cy=unset
              label lblSavingsAccount  w=preferred h=preferred top=20dp left=25dp skin=sknSwLbl0b0c2420Bx7a27 text="Savings account" b2.text=Savings b3.left=16dp b3.w=80% b3.skin=sknSwLbl0b0c2416Bxf3b8 b2.top=20dp b3.top=14dp
              label lblEarnUp4  w=82.5% h=preferred minh=42dp top=8dp left=25dp skin=sknSwLbl6a6e8c14xeaf1 align=1 text="Earn up to 4.20% p.a. with flexible access to your money." b2.minh=42dp b3.left=16dp b3.w=80% b3.skin=sknSwLbl6a6e8c12x0844 b3.minh=32dp b3.text="Earn up to 4.20% p.a. on your balance" b3.top=5dp
              flex flxPanel2  layout=horizontal w=82.5% h=17dp top=37dp left=25dp b3.left=13dp b3.w=80% b3.top=0dp b2.top=14dp b2.left=22dp cx=unset
                button btnExplore3Products  w=132dp h=21dp top=0dp left=0dp skin=sknSwBtnffffff14Bx72ae text="Explore 3 products" b3.skin=sknSwBtnffffff12Bx31e4 b3.w=68dp b3.text="3 products"
                image imgIcon8  w=16dp h=16dp src=fig9b0c3d8b0f.png top=0dp left=1.7% b2.top=3dp b2.left=0.9% b3.left=0.2% cx=unset cy=unset
            flex flxCurrentAccount  layout=vertical w=48.3% h=250dp top=0dp left=3.4% skin=sknSwFlxffffffR24x7e5a b2.h=230dp b3.h=179dp b2.left=1.8% b2.w=49.1% b3.left=3.3% b3.w=47.1% cx=unset
              image imgIcon9  w=52dp h=52dp src=fig7e2469c405.png top=25dp left=25dp b3.left=16dp b3.w=44dp b3.h=37dp b2.top=24dp b2.left=24dp b3.top=16dp cx=unset cy=unset
              label lblCurrentAccount  w=preferred h=preferred top=20dp left=25dp skin=sknSwLbl0b0c2420Bx7a27 text="Current account" b3.left=16dp b3.w=80% b3.skin=sknSwLbl0b0c2416Bxf3b8 b2.left=24dp b2.top=20dp b3.top=14dp
              label lblEverydayBankingWith  w=82.5% h=preferred minh=42dp top=8dp left=25dp skin=sknSwLbl6a6e8c14xeaf1 align=1 text="Everyday banking with a free debit card and instant transfers." b2.minh=42dp b3.left=16dp b3.w=80% b3.skin=sknSwLbl6a6e8c12x0844 b3.minh=32dp b3.text="Everyday banking with a free debit card" b2.left=24dp b3.top=5dp
              flex flxPanel3  layout=horizontal w=82.5% h=17dp top=37dp left=25dp b3.left=13dp b3.w=80% b3.top=0dp b2.top=14dp b2.left=22dp cx=unset
                button btnExplore2Products  w=132dp h=21dp top=0dp left=0dp skin=sknSwBtnffffff14Bx72ae text="Explore 2 products" b3.skin=sknSwBtnffffff12Bx31e4 b3.w=68dp b3.text="2 products"
                image imgIcon10  w=16dp h=16dp src=fig02ecc4011d.png top=0dp left=1.7% b2.top=3dp b2.left=0.9% b3.left=0.2% cx=unset cy=unset
          flex flxTermDeposits  layout=horizontal w=49.2% h=preferred top=24dp left=1.7% b2.left=0dp b2.top=12dp b2.w=100% b3.left=0dp b3.top=0dp b3.w=100% cx=unset autogrow=1
            flex flxTermDeposits2  layout=vertical w=48.3% h=250dp top=0dp left=0dp skin=sknSwFlxffffffR24x7e5a b2.h=230dp b3.h=156dp b2.w=49.1% b3.w=47.1% cx=unset
              image imgIcon11  w=52dp h=52dp src=fig67c3ae1256.png top=25dp left=25dp b3.left=16dp b3.w=44dp b3.h=37dp b2.top=24dp b3.top=5dp cx=unset cy=unset
              label lblTermDeposits  w=preferred h=preferred top=20dp left=25dp skin=sknSwLbl0b0c2420Bx7a27 text="Term deposits" b3.left=16dp b3.w=80% b3.skin=sknSwLbl0b0c2416Bxf3b8 b2.top=20dp b3.top=14dp
              label lblLockInFixed  w=82.5% h=preferred minh=42dp top=8dp left=25dp skin=sknSwLbl6a6e8c14xeaf1 align=1 text="Lock in fixed returns for 1 to 60 months." b2.minh=42dp b3.left=16dp b3.w=80% b3.skin=sknSwLbl6a6e8c12x0844 b3.minh=32dp b3.text="Lock in fixed returns from 1 to 60 months" b3.top=5dp
              flex flxPanel4  layout=horizontal w=82.5% h=17dp top=37dp left=25dp b3.left=13dp b3.w=80% b3.top=0dp b2.top=14dp b2.left=22dp cx=unset
                button btnExplore4Products  w=132dp h=21dp top=0dp left=0dp skin=sknSwBtnffffff14Bx72ae text="Explore 4 products" b3.skin=sknSwBtnffffff12Bx31e4 b3.w=68dp b3.text="4 products"
                image imgIcon12  w=16dp h=16dp src=fig86b31c6371.png top=0dp left=1.7% b2.top=3dp b2.left=0.9% cx=unset cy=unset
            flex flxLoans  layout=vertical w=48.3% h=250dp top=0dp left=3.4% skin=sknSwFlxffffffR24x7e5a b2.h=230dp b3.h=156dp b2.left=1.8% b2.w=49.1% b3.left=3.3% b3.w=47.1% cx=unset
              image imgIcon13  w=52dp h=52dp src=fig60f7ff0491.png top=25dp left=25dp b3.left=16dp b3.w=44dp b3.h=37dp b2.left=24dp b2.top=24dp b3.top=5dp cx=unset cy=unset
              label lblLoans  w=preferred h=preferred top=20dp left=25dp skin=sknSwLbl0b0c2420Bx7a27 text=Loans b3.left=16dp b3.w=80% b3.skin=sknSwLbl0b0c2416Bxf3b8 b2.left=24dp b2.top=20dp b3.top=14dp
              label lblPersonalCarAnd  w=82.5% h=preferred minh=42dp top=8dp left=25dp skin=sknSwLbl6a6e8c14xeaf1 align=1 text="Personal, car and home finance with quick decisions." b2.minh=42dp b3.left=16dp b3.w=80% b3.skin=sknSwLbl6a6e8c12x0844 b3.minh=32dp b3.text="Personal, car and home finance" b2.left=24dp b3.top=5dp
              flex flxPanel5  layout=horizontal w=82.5% h=17dp top=37dp left=25dp b3.left=13dp b3.w=80% b3.top=0dp b2.top=14dp b2.left=22dp cx=unset
                button btnExplore3Products2  w=132dp h=21dp top=0dp left=0dp skin=sknSwBtnffffff14Bx72ae text="Explore 3 products" b3.skin=sknSwBtnffffff12Bx31e4 b3.w=68dp b3.text="3 products"
                image imgIcon14  w=16dp h=16dp src=fig95229d67cd.png top=0dp left=1.7% b2.top=3dp b2.left=0.9% b3.left=0.2% cx=unset cy=unset
        flex flxNotSureWhich  layout=free w=100% h=62dp top=28dp left=0dp skin=sknSwFlxffffffR20x616b b2.w=100% b3.top=0dp b3.layout=vertical b3.h=39dp b2.top=20dp b2.h=58dp b3.skin=slFbox cx=unset
          flex flxNotSureWhich2  layout=horizontal w=45.2% h=20dp top=21dp left=25dp b2.h=73dp b3.left=16dp b3.top=21dp b3.w=94.6% b3.h=0dp b3.visible=false b2.top=18dp b2.left=20dp cx=unset
            image imgIcon15  w=20dp h=20dp src=figf04e6f06f7.png top=0dp left=0dp b3.visible=false cx=unset cy=unset
            label lblNotSureWhich  w=preferred h=preferred top=1dp left=12dp skin=sknSwLbl0b0c2415Bx8643 text="Not sure which one fits?" b2.top=0dp
            label lblCompareRatesFees  w=preferred h=preferred top=1dp left=0.8% skin=sknSwLbl6a6e8c15x0cec text="Compare rates, fees and features side by side." b2.visible=false
          flex flxPanel6  layout=horizontal w=180dp h=18dp top=22dp right=25dp b2.h=73dp b3.left=105dp b3.top=0dp b3.w=94.6% b2.top=16dp b2.right=18dp cx=unset
            button btnCompareAllProducts  w=160dp h=22dp top=0dp left=0dp skin=sknSwBtnffffff15Bx318e text="Compare all products" b2.text="Compare all" b3.skin=sknSwBtnffffff14Bx72ae b3.w=150dp b2.left=62dp b2.w=99dp
            image imgIcon16  w=16dp h=16dp src=fig26d97a0783.png top=1dp left=3.4% b2.top=4dp b2.left=0% cx=unset cy=unset
          flex flxEnd2  layout=vertical w=100% h=21dp top=0dp left=0dp visible=false b3.visible=true cx=unset
