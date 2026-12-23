import asyncio

from api_client import (
    ApiError,
    add_radarr,
    fetch_tmdb_results,
    grab_radarr_release,
    interactive_search_radarr,
    radarr_lookup,
)

from radarr import check_availability_radarr, search_and_grab_radarr


async def main() -> None:
    ######################
    # Recherche du media #
    ######################

    media_query = input("nom du media : ")
    medias = await fetch_tmdb_results(media_query)
    if medias == []:
        print("Aucun résultat")
        return
    for i in medias:
        print(
            (i.get("title") + " | movie")
            if i.get("title")
            else (i.get("name") + " | show")
        )
        print("##################")

    choice = -1
    while not (0 <= choice <= (len(medias) - 1)):
        choice = int(input("choisir le media : "))

    if i.get("title"):  # movie
        movie_id = await check_availability_radarr(media=medias[choice])
        if not movie_id:
            return
        await search_and_grab_radarr(movie_id=movie_id)


if __name__ == "__main__":
    asyncio.run(main())
