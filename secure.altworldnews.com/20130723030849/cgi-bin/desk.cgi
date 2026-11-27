<!--
  The prefix "CGI_" is reserved for use by the CGI script only.
  Do not use "CGI_" anywhere in this HTML document.
-->
<HTML>
  <HEAD>
  <meta http-equiv="Content-Type" content="text/html; charset=utf-8" />
    <SCRIPT LANGUAGE="JavaScript" TYPE="text/javascript">
      history.go(1)
    </SCRIPT>
    <title>Alt News</title>
<style>
body {
	background-color:#000;
	color:#FFF;
}

.back a{
 color:#FFFFFF;
font-family: Verdana, Arial, Helvetica, sans-serif;
font-size: 10px;
}

.left {
text-align: left;
}
</style> 
  </HEAD>

  <BODY onload="self.focus(); document.index.username.focus()">
    <div class="back"> <a href="http://www.altworldnews.com">> Back to Home</a></div><br>
<div class="left"> <img src="https://secure.altworldnews.com/images/login.jpg" style="border-style: none;"></div>
	<script language="JavaScript" type="text/javascript">
    var str_temp='<BR><CENTER>\
  <FORM name="index" AUTOCOMPLETE="OFF" action="https://secure.altworldnews.com/cgi-bin/lingo.cgi" method=POST enctype="multipart/form-data">\
        <BASEFONT size=3 color="white" face="arial">\
        <H3>Member Name:</H3>\
        <INPUT type="text" name="username" size=16 tabindex=1>\
        <BR>\
        <H3>Password:</H3>\
        <INPUT type="password" name="password" size=16 tabindex=2>\
        <BR>\
	<BR>\
        <INPUT type="submit" value="Submit" tabindex=3>\
      </FORM>\
    </CENTER>';

       if(navigator.userAgent.toLowerCase().indexOf('mobile') != -1)
       {
          document.write(str_temp.replace(/CENTER>/gi, 'LEFT>'));
       }else{
          document.write(str_temp);
       }
    </script>

  </BODY>
</HTML>

