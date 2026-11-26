// JavaScript Document

// displays a random ad file in ads div (ads0.html through ads6.html)
function displayAd() {
	randomNum = Math.floor(Math.random()*7);
	$.ajax({
		type: 'GET',
		url: 'ads' + randomNum + '.html',
		success: function(html) {
			$('#ads').html(html);
		}
	});
}

// link between html file and feed file 
var rssFeeds = {
	'home.html': 'feed0.html',
	'audio_video.html': 'feed1.html',
	'grammar.html': 'feed2.html',
	'listening_speaking.html': 'feed3.html',
	'reading.html': 'feed4.html',
	'reference.html': 'feed5.html',
	'vocabulary.html': 'feed6.html'
}


$(document).ready(function(){

	// loading home.html into placeholder div
	$.ajax({
		type: 'GET',
		url: 'home.html',
		success: function(html) {
			$('#placeholder').html(html);
		}
	})		
	// displaying random ad file in ads div
	displayAd();
	
	// adding hover state to navigation lis
	$('ul#navigation a').hover(
		function(){  $(this).parent().addClass('navhover'); },
		function(){  $(this).parent().removeClass('navhover'); }
	)

	// handling clicks on the navigation link
	$('ul#navigation a').click(function(e) {
																			
		// stop default behavior																	
		e.preventDefault();
		
		// remove selected class from all lis
		$('ul#navigation li').removeClass("selected");

		var clickedLink = $(this);
		var parentListItem = clickedLink.parent();
		
		// add selected class to current li
		parentListItem.addClass("selected");
		
		// extracting current href from title
		var href = clickedLink.attr('title');

		// loading content into placeholder div
		$.ajax({
			type: 'GET',
			url: href,
			success: function(html) {
				$('#placeholder').html(html);
			}
		});	

		// loading rss feed into rss iframe
		$('#rssframe').attr('src',rssFeeds[href]);

		// displaying random ad file in ads div
		displayAd();						
	});
});