# 7-minute presentation

## 1. Hook and question, 45 seconds

Specialty coffee is a growing market in France, with many small roasters selling online. Before choosing an origin or a price, we need to know which origins are already everywhere, and which ones are rare. This information exists, but it is spread across the roasters' websites. No database brings it together.

So I decided to collect it myself, from their online shops.

## 2. Which websites, which data, why, 1 minute 15

I started by listing 17 roasters. For each one, I checked whether it had an online shop, and which technology it runs on. I removed 4 without an online shop and kept 7: Café Coutume, Loutsa, Belleville, Terres de Café, Lomi, Brûlerie Möka in Marseille, and Cafés Richard, an industrial brand, as a point of comparison.

For each coffee, I collect the name, the price, the weight, the availability and the description. From the description, I find the origin, the process and the tasting notes. And with the price and the weight, I compute the price per kilo, otherwise we cannot compare a 250 gram bag with a 1 kilo bag.

These are product data, not personal data, so GDPR does not apply.

What is interesting is that these 7 websites are not built the same way, so I could not scrape them all in the same way.

## 3. The techniques, 2 minutes

I followed the rule from the lectures: the simplest source first, and the browser only at the end.

Coutume and Loutsa are on Shopify. Shopify has a hidden API, products.json, which gives the whole catalogue in JSON. This is the simplest case.

Belleville is also on Shopify, but this API is blocked. So I go through the robots.txt, which gives the address of the sitemap. The sitemap lists all the products, and for each one I read a small JSON file.

Terres de Café and Richard are on PrestaShop. There I build a real crawler: I go through the category pages with the pagination to find the product pages. Then on each product page, I read the JSON-LD, a block of data that the website puts there for Google.

Möka is on WooCommerce, which also has a public API.

And Lomi is a JavaScript website. There I use Selenium, but only to listen to the page's network traffic and find the API it calls. Then I call this API directly, without a browser.

In the code, each website is just a few lines in this file, with its technique. Adding a website means adding these lines.

But being able to scrape a website does not mean we can do it in any way we like.

## 4. Responsible scraping, 45 seconds

All the requests go through one single file. Before each request, it checks the robots.txt. My User-Agent honestly says that this is a student project. There is a 2 second pause between requests, and if the website answers 429, too many requests, I wait for the time it asks. And I deliberately left out customer reviews, because customers' names are personal data.

Once the data is collected, it still has to be made usable.

## 5. Pipeline and Docker, 1 minute

The pipeline is ETL. I clean the data in Python: I remove what is not coffee, like cups or subscriptions, I read the weight, and I find the origin and the process. Then pydantic checks each row. For example, an impossible price per kilo is rejected and written in the log. Then everything goes into MongoDB, with the price history at each run.

Everything is dockerized: MongoDB, Chrome for Selenium, the scraper and the dashboard. One single command starts everything. Here we can see the log of the last run, website by website.

And now, what this data tells us.

## 6. Results, 1 minute

I collected [number] coffees. The price per kilo goes from [X] euros at [the cheapest] to [Y] euros at [the most expensive]. The origins that dominate the offer are [...]. They make up [__] percent of the coffees. On the other side, [number] origins have only one or two coffees each. For example, Madagascar appears in [number] coffee at [number] roaster out of 7. So the less represented origins are [a niche / a real gap / a premium spot] in this market.

This is competitor analysis: it helps to choose an origin, a price and a positioning.

## 7. Limits and next steps, 15 seconds

The main limit is that the origin is sometimes written as free text, so some coffees stay without an origin. As next steps, I would run the scraper every day to follow the prices, and use an LLM like in lab 5 to read the descriptions. Thank you, I am ready for your questions.

## If the teacher asks why there is no sentiment analysis

Customer reviews contain names, so they are personal data. The lecture shows exactly this case. I preferred to stay with product data, with no GDPR risk. And for my question, prices and origins are more useful than reviews.
