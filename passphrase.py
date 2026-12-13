"""Random passphrases made of common words, for the "Suggest a strong passphrase" link.

Six words picked at random from 2,458 give about 68 bits: far more guesses than anyone
could try against a vault, and still something a person can type and remember.
"""

from __future__ import annotations

import math
import secrets

DEFAULT_WORDS = 6

# Common, easy-to-spell words of 3 to 8 letters, chosen for this app.
_WORDS = """
aardvark abacus able absorb achieve acorn acre acrobat action active adapt adjust admiral admire
advance advice advise agate agent agile agree aim airplane airport alarm album alert algebra alley
allow alloy almond alpaca alphabet alpine amaze amber amethyst ample amulet amuse anchor anchovy
ancient angle anise answer ant anteater antelope antenna anthem anvil ape appear applaud apple
approve apricot apron aqua arc arcade arch archery arctic area arena armchair aroma arrange arrive
arrow artist ask aspect aspen assemble assist asteroid astral athlete atlas atoll atom atomic attach
attic aurora author autumn avenue avocado awake awaken axle azalea azure baboon backpack bacon badge
badger bag bagel baggage bagpipe baguette bake baker bakery balance balcony ball ballad ballet
balloon balmy bamboo banana band bandana banjo banker banner banquet baobab barber bargain barley
barn barrel barrier baseball basement basil basin basis bask basket bassoon bat bathe bathrobe
bathtub baton battery bay bayou bazaar beach bead beagle beaker beam bean beanie bear beauty beaver
bed bee beech beet beetle begin begonia beige believe bell belt bench bend berry bicycle bike binder
bingo birch biscuit bison bisque bistro black blanket blazer blend blender blink blizzard bloom
blossom blouse blue bluebell bluebird bluejay bluff boar boast boat bobcat bold bolt bonfire bongo
bonnet bonus book bookcase bookmark boost boot borrow bottle boulder bounce bouquet boutique bow
bowl bowling box bracelet bramble bran branch brass brave bravery bread breathe breeze breezy brew
brick bridge brie brigade bright brioche brisk brisket broad broccoli bronze brook broom broth brown
brownie browse brunch brush bubble bubbly bucket buckle budget buffalo buffer buffet bugle build
builder bulb bull bulldog bundle bungalow bunny burger burrito bus bush busy butler butte butter
button buzz cab cabaret cabbage cabinet cable cactus cafe cake calendar calf caliper call calm camel
camellia camera camp campus canal canary candid candle candy canoe canoeing canopy canvas canyon cap
cape capsule captain capture caramel caravan carbon card cardigan career careful cargo caribou
carnival carousel carpet carriage carrot carry cart carton cartoon carve carving cascade cashew
casual cat catalog catch catfish cattle cave cavern caviar cedar celery cellar cello census century
cereal chair chalet chalice chalk champion chance change channel chant chapel chapter charm chase
chat cheddar cheer cheerful cheese chef chemist cherry chess chestnut chew chick chicken chickpea
chili chilly chimney chipmunk chirp chisel chive choice chop chorus chowder chrome chutney cider
cinema cinnamon cipher circle circuit circus citadel citrus city civic clam clamp clap clarinet
classic clay clean clear clerk clever cliff climate climb clinic cloak clock closet cloth cloud
cloudy clove clover cluster coach coast coat cobalt cobbler cobra cockatoo cocoa coconut cod coffee
coil coin colander collar collect college collie color colt column comb combo comedy comet comfort
compass compose compost compute concert condor cone confetti connect console contest cook cookbook
cookie copper copy coral cord cork corn corner cornet cornmeal corridor cosmic cosmos costume
cottage cotton couch cougar count courage court couscous cove cow cowboy coyote cozy crab cracker
cradle craft crane crate crater crawl crayon cream create credit creek crepe crescent crest cricket
crimson crisp crispy crocus cross crouton crow crown cruise crumpet crunchy crystal cub cube cuckoo
cucumber cuddly cumin cumulus cup cupcake curious curly current curry curtain curve cushion custard
cutlery cyan cycle cyclone cylinder cymbal cypress dabble dahlia daisy dance dancer dapper daring
dart dash date dawn daydream daylight dazzle decade decide decimal deep deer define deliver delta
denim dentist deputy desert design designer desk detect detour devise dew dial diamond diary dig
digit dill dine dingo dinner diploma direct discover discuss dish dive diver dock doctor dodge dog
dogwood dolphin domain dome domino donkey donut doodle door doorbell doorway dot dough dove draft
dragon drama drawer drawing dream dreamy dress dresser drift drill drink drive drizzle drum drummer
duck duckling dumpling dune dusk dustpan dusty dynamo dynasty eager eagle early earmuffs earth
earthy easel easy ebony echo eclipse edamame editor eel effort eggplant egret electron elegant
element elephant elf elk ellipse embark ember emblem emerald emerge empire emu enchant encore endure
energy engine engrave enjoy ensure enter envelope epic episode equation equinox eraser escape
espresso essay estuary evening event evolve exact examine excel expand explain explore express fable
fabled fabric factory fair fairway fairy faithful falafel falcon famous fan fancy fanfare farm
farmer fast fasten faucet fawn fearless feast feather feisty felt fence fencing fennel fern ferret
ferry festival festive feta fetch fiber fiction fiddle field fig figure film filter finch fine fir
firefly firework firm fish fishing fitness fix fjord flag flagship flamingo flannel flare flask
fleece fleet flexible flicker float flock flora floral florist flour flow flower fluent fluffy flute
flutter fly foal focus focused fog fold folder folklore follow fondue football foothill forecast
forest forge fork formal formula fort fortress fortune fossil fountain fox fraction fragment
fragrant frame freedom freezer fresh fridge friendly fries frog frolic frost frosty frozen frugal
fudge funnel funny future fuzzy gadget galaxy gale gallant gallery gallon gallop garage garden
gardener gardenia garlic garnet garnish gateway gather gavel gaze gazebo gazelle gecko gelato
gemstone genie genius gentle genuine geranium gerbil geyser giant gibbon gifted giggle gilded ginger
giraffe gizmo glacier glad glade glance glass gleaming glen glide glider glimmer glimpse global
globe glory glossy glove glow glowing gnocchi gnu goat goblet goggles gold golden goldfish golf
gondola gong good goose gopher gorge gorilla gouda gown grab grace graceful grand granite granola
grape grass grassy grater gravel gravity gravy gray graze great green greet grid griffin grill grin
grizzly grouse grove grow guard guava guess guide guitar gulf gumbo gumdrop guppy gust gymnast habit
haddock hail halibut hallway ham hammer hammock hamster handle hanger happy harbor hardy hare
harmony harp harvest hasten hasty hat hatch haven hawk haze hazelnut headband headline heal healthy
hearty heath heather heavy hedge hedgehog heirloom helium helix helmet help helpful herb hero heron
herring hexagon hibiscus hidden highland highway hike hiker hiking hill hilltop hinge hippo history
hobby hockey holiday hollow hometown homework honest honey honeyed honor hoodie hook hoop hop
hopeful horizon hornet horse hose host hotel hound hover hub hum humble hummus humor husky hustle
hut hydrogen hyena ibis iceberg icicle icon icy idea ideal igloo iguana image imagine impact impala
index indigo ink inlet insight inspire invent inventor invite iris iron island isle item ivory ivy
jackal jacket jackpot jade jaguar jalapeno jam jamboree jar jasmine javelin jay jazz jeans jeep
jelly jersey jester jet jewel jigsaw jingle jockey jog jogging join jolly journal journey jovial joy
joyful jubilee judge judo jug juggle juggler juice jumbo jump jungle juniper justice kale kangaroo
karaoke karate kayak kazoo kebab keen keep keepsake kelp kernel kestrel ketchup kettle key keyboard
keynote keystone khaki kick kimono kind kindle kindly kindness king kingdom kiosk kitchen kite
kitten kiwi knead knight knit knitting knob knock knoll koala krill kumquat label lace lacrosse
ladder ladle ladybug lagoon lake lamb lamp landmark language lantern laptop larch large lark lasagna
laser lasting latch latte laugh laughter launch laurel lava lavender lavish lawyer layer lead leader
leaf leafy learn leather ledger leek legacy legend leggings leisure lemming lemon lemonade lemur
lens lentil leopard lesson lettuce level liberty library lichen licorice lift light likely lilac
lily limber lime limerick linen linger lion listen little lively lizard llama lobby lobster local
locker locket lodge loft lofty logo lookout loop lotus lounge loyal lucid lucky luggage lullaby
lumber luminous lunar lunch lush luxury lychee lynx lyric macaroni macaw mackerel magenta magic
magma magnet magnolia magpie mahogany mailbox mainland majestic major mallard mallet mammoth manatee
mandolin mango manor mansion mantel mantis map maple marathon marble marbled march margin marigold
marimba marker market marlin marmot maroon marsh marvel marzipan mask mastiff mat matrix mauve mayor
maze meadow measure meatball mechanic medal medley meerkat mellow melody melon melt memory mend
mentor merchant meringue mermaid merry mesa meteor meter method midnight mighty mild milk mill mime
miner mineral mingle mink minnow mint minute mirror mission mist misty mitten mix mixer mocha modern
modest module molasses mole molecule moment monarch mongoose monitor monkey monsoon moon moonbeam
moose mop morning mosaic moss mossy moth motif motion motor mountain mouse move movie muesli muffin
mug mulch mule munch mural museum mushroom music musical muskrat mustard myrtle mystery mystic myth
nacho napkin narrate narrow narwhal native nature nautical navigate navy neat nebula necklace
necktie nectar needle neon nestle network neutron newt nibble nickel nifty nimble nitrogen noble nod
nomad noodle noon normal notebook notice notion nougat nova novel novice nucleus nugget number nurse
nurture nutmeg nutshell nylon oak oar oasis oatmeal oboe observe ocean ocelot ochre octopus odd
office okapi okra olive omelet onion onyx opal open opera opossum option oracle orange orbit orca
orchard orchid order orderly oregano organ organic organize origami oriole ornament ornate osprey
ostrich otter outback outcome outline oval oven overalls overture owl oxygen oyster pace packet
paddle paella page pagoda paint painter painting pajamas palace palette pan pancake panda panel
pansy panther pantry papaya paper paprika parade paradise parakeet parasol parcel park parka parlor
parrot parsley parsnip passage passport pasta pastel pastry pasture patch path patient patio pattern
pause pavilion peaceful peach peacock peak peanut pear pearl pebble pecan pedal peek pelican pen
pencil pendant penguin pentagon peony pepper perch perfect period pesto petal petunia pheasant
phoenix photon physics piano piccolo pick pickle picnic picture pie pier pigeon piglet pike pilgrim
pillar pillow pilot pin pine pinecone pink pinnacle pinwheel pioneer pipe pirate piston pita pitcher
pivot pixel pixie pizza plain plan planet plank plant planter plate plateau platinum platter play
playful plaza pleasure plenty pliers plover plucky plug plum plumber plunge plush pocket poem poet
poetry poised polar polecat polenta polish polite polka pollen polygon poncho pond ponder pony
poodle popcorn poplar poppy popular porch porpoise porridge port portal portrait possum postcard
poster pot potato potion potter pottery pouch pour prairie praise praline prance precise prepare
preserve pretty pretzel pride prime primrose prince princess print prism pristine proceed profile
promise prosper proton proud prowl puck pudding puffin pug pull pulley pulsar puma pumpkin puppy
purple purpose push puzzle pyramid python quail quaint quantum quarry quarter quartet quartz quasar
quench quest question quiche quick quiet quilt quilting quinoa quirky quiz quota rabbit raccoon race
racing racket radar radiant radiate radio radish radius raft ragtime railroad rain rainbow raincoat
rainfall raisin rake ram ramble ramp ranch range ranger rapid rare rasp rattle raven ravine ravioli
reach read ready realm reason rebuild rebus recall recipe record recorder recover red redwood reef
referee reflect refresh regal reggae region reindeer rejoice relax relay relish remote renew repair
rescue rest restore revise revive reward rhino rhubarb rhythm ribbon rice ricotta riddle ride rider
ridge ring rinse ripple risotto ritual river roadmap roam roast robe robin robot robust rock rocket
rodeo roll romance rooster rope rose rosy round routine rover row rowing royal ruby rug rugby rugged
ruler run rune rust rustic rustle saddle safe safety saffron saga sage sail sailboat sailing sailor
salad salami salmon salsa salty samba sample sand sandal sander sandwich sandy sapling sapphire
sardine satchel satin sauce saucer sausage savanna savor savvy saw scale scallop scamper scan scarf
scarlet scatter scenery scenic scepter scheme scholar school science scissors scone scooter scout
screen screw scribble script scroll sculpt scurry seagull seahorse seal search seashell seashore
seaside season seasoned seaweed secret sector seed segment sensor sepia sequel sequoia serene series
sesame settle sew shadow shady shallot shark sharp sheep sheer shelf shelter sherbet sheriff shimmer
shine shiny shipyard shop shore shorts shovel showcase shrew shrimp shrine shrub shuffle shutter
shuttle signal silence silent silicon silk silky silver simmer simple sincere sing singer sink sip
sitar sitcom skate skater skating skewer skiing skillet skim skip skirt skunk sky skyline slate sled
sledge sleek sleep sleepy sleet slide slim slipper slogan slope sloth slumber smart smile smooth
smoothie snail snake snappy sneaker sniff snooze snorkel snow snowball snowfall snowman snowy snug
soap soar soccer social sock socket soda sofa soft soil solar solid solo solstice solve sombrero
sonar sonata song songbird sonic sonnet sorbet sort souffle soup sow spade spark sparkle sparkly
sparrow spatula spectrum speedy sphere spicy spider spin spinach spiral spirit splash splendid
sponge spool spoon sporty spring sprint sprite sprocket sprout spruce spry square squash squeeze
squid squirrel stack stadium stairway stallion stamina stamp stanza stapler star stardust starfish
starling starlit starship start stately station statue status steady steak steel steer stellar
stencil stew sticker stingray stir stockpot stone stool stork storm story stove strainer stream
street stretch stride string stroll strudel strum studio study sturdy sturgeon sublime subtle subway
success suede sugar sugary suitcase summer summit summon sun sunbeam sundae sundial sunlight sunlit
sunny sunrise sunset sunshine super supper surf surface surfing surgeon surprise sushi swallow swamp
swan sweater sweet swift swim swimming swing swirl switch sycamore symbol symphony syntax syrup
table tablet tackle taco tactful tadpole tahini tailor talent talisman tall tally tamale tame tan
tangelo tango tape tapioca tapir target tart tasty tea teach teacher teacup teal teapot temple tempo
tender tennis tent terrier textbook texture theater theorem theory thicket thimble think thistle
thorough thought thread thrifty thrive throne throw thrush thunder thyme ticket tickle tide tidy
tiger tile timber timely timpani tin tinker tiny titanium toad toast toaster today toffee tofu token
tomato tomorrow tongs tool toolbox toolkit topaz topic tortilla tortoise toss toucan tough tourist
towel tower town toy trace tractor trail trailer trainer tram tranquil travel tray treasure tree
treetop trek trellis triangle trick trickle trim trio triumph trivia trombone trophy tropical
tropics trot trout trowel truck truffle trumpet trunk trust trusty truth tuba tugboat tulip tumble
tuna tundra tune tunic turbine turkey turnip turtle tutor tuxedo tweed twilight twirl twist typhoon
ukulele umber umbrella umpire uncover unfold unicorn uniform unite unity universe unwind upbeat
update uplift upstream urban urchin useful utensil valiant valley value van vanilla vapor vase vast
vector velocity velvet venture venue veranda verdant verse version vertex vessel vest vibrant
victory viking villa village vine vineyard vintage violet violin viper vise vision visit visitor
visor vivid vocal volcano vole volley voltage vortex vote voucher voyage voyager waddle wade waffle
wagon waiter walk wallaby wallet walnut walrus waltz wand wander warbler warden warm wasabi wash
wasp watch waterway wave wavy wayfarer weasel weather weave weaver weekend welcome wetland whale
wharf wheat wheel whisk whisper whistle white wicker wide widget wiggle wild wildcat willow win wind
windmill window windy wink winter wire wiry wisdom wise wish wishbone witty wizard wok wolf wombat
wonder wondrous wooden woodland woods wool workshop worm worthy wreath wren wrench write writer
yacht yak yam yarn yawn yearn yellow yeti yield yodel yoga yogurt young yoyo zany zealous zebra
zenith zephyr zeppelin zesty zigzag zinc zinnia zipper zippy zone zoo zoom zucchini
"""
WORDS = tuple(_WORDS.split())


def suggest(words: int = DEFAULT_WORDS, sep: str = "-") -> str:
    """A passphrase of random words, e.g. "maple-orbit-velvet-canoe-brisk-lantern"."""
    return sep.join(secrets.choice(WORDS) for _ in range(words))


def strength_bits(words: int = DEFAULT_WORDS) -> float:
    """How many bits of randomness a suggested passphrase has."""
    return words * math.log2(len(WORDS))
