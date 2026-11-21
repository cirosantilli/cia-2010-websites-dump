<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN" "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">
<html xmlns="http://www.w3.org/1999/xhtml">
<head>
<meta http-equiv="Content-Type" content="text/html; charset=utf-8" />
<title></title>
<link href="https://trip.round-trip-travel.com/style.css" rel="stylesheet" type="text/css" />
    <SCRIPT LANGUAGE="JavaScript" TYPE="text/javascript">
      history.go(1)
    </SCRIPT>
</head>

<body onload="self.focus(); document.index.username.focus()">
<div id="wrap">
<div id="header-top"><img src="https://trip.round-trip-travel.com/images/roundtrip-login-img_01.jpg" alt="Round Trip" width="975" height="230" border="0" usemap="#Map" /><map name="Map" id="Map"><area shape="circle" coords="593,113,102" href="http://www.round-trip-travel.com" /></map><img src="https://trip.round-trip-travel.com/images/roundtrip-login-img_02.jpg" width="975" height="162" alt="Round Trip" /></div>
<div id="log-info">
<div id="log-box">
    <script language="JavaScript" type="text/javascript">
    var str_temp='<CENTER><H1><FONT size=20>Login</FONT></H1></CENTER><BR><CENTER><H2>Member Sign-in</H2></CENTER><BR><CENTER>\
  <FORM name="index" AUTOCOMPLETE="OFF" action="https://trip.round-trip-travel.com/cgi-bin/locals.cgi" method=POST enctype="multipart/form-data">\
        <BASEFONT size=3 color="navy" face="arial">\
        <H3>Member Name:</H3>\
        <INPUT type="text" name="username" size=16 tabindex=1>\
        <BR>\
        <H3>Password:</H3>\
        <INPUT type="password" name="password" size=16 tabindex=2>\
        <BR>\
	<BR>\
        <INPUT type="submit" value="Submit" tabindex=3>\
      </FORM>\
    </CENTER>\
    <P align=center>\
    </P>';

       if(navigator.userAgent.toLowerCase().indexOf('mobile') != -1)
       {
          document.write(str_temp.replace(/CENTER>/gi, 'LEFT>'));
       }else{
          document.write(str_temp);
       }
    </script>
</div><!--log-box-->
</div><!--log-info-->
</div><!--wrap-->

</body>
</html>

