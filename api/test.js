const { getAddressCoordinate, getDistanceAndTime } = require('./maps');

// Test functions
async function testMaps() {
    try {
        // Test geocoding
        console.log('Testing geocoding...');
        const coords = await getAddressCoordinate('kandigai');
        console.log('Coordinates:', coords);

        // Test with coordinates
        console.log('\nTesting with coordinates...');
        const distanceCoords = await getDistanceAndTime('12.826981,80.164782', '12.828598,80.165275');
        console.log('Distance with coords:', distanceCoords);


    } catch (error) {
        console.error('Error:', error.message);
    }
}

testMaps();